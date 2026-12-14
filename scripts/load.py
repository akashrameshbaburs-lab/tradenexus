#!/usr/bin/env python
"""Validate and load TradeNexus CSV data with provenance.

- reference files: countries.csv, commodities.csv
- fact file: trade_flows.csv
- SHA-256 checksum and a row in ingestion_runs for every load
- duplicate facts are rejected by the unique constraint (ON CONFLICT DO NOTHING)
- inserts are batched

Usage:
    .venv\\Scripts\\python.exe scripts\\load.py --create-schema
    .venv\\Scripts\\python.exe scripts\\load.py --csv data\\trade_flows.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import func, insert, select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.database import build_engine, build_sessionmaker  # noqa: E402
from app.models import Base, Commodity, Country, IngestionRun, TradeFlow  # noqa: E402
from app.views import ensure_views  # noqa: E402

COUNTRIES_PATH = PROJECT_ROOT / "data" / "countries.csv"
COMMODITIES_PATH = PROJECT_ROOT / "data" / "commodities.csv"
FLOWS_PATH = PROJECT_ROOT / "data" / "trade_flows.csv"

UNIQUE_COLUMNS = ["year", "month", "reporter_iso", "partner_iso", "flow", "hs_code"]
MAX_VALUE = Decimal("1000000000000000")


@dataclass
class LoadResult:
    ingestion_run_id: int
    source: str
    checksum: str
    rows_seen: int
    loaded: int
    skipped_duplicates: int
    rejected_invalid: int
    errors: list[str] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def upsert_rows(session: Session, table: Any, rows: list[dict[str, Any]], key: str) -> None:
    if not rows:
        return
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        stmt = pg_insert(table).values(rows)
        update_cols = {c: getattr(stmt.excluded, c) for c in rows[0] if c != key}
        stmt = stmt.on_conflict_do_update(index_elements=[key], set_=update_cols)
    elif dialect == "sqlite":
        stmt = sqlite_insert(table).values(rows)
        update_cols = {c: getattr(stmt.excluded, c) for c in rows[0] if c != key}
        stmt = stmt.on_conflict_do_update(index_elements=[key], set_=update_cols)
    else:  # pragma: no cover - other backends are not supported
        stmt = insert(table).values(rows)
    session.execute(stmt)


def load_reference_data(
    session: Session,
    countries_path: Path = COUNTRIES_PATH,
    commodities_path: Path = COMMODITIES_PATH,
) -> tuple[int, int]:
    with countries_path.open(newline="", encoding="utf-8") as handle:
        countries = [
            {
                "iso2": row["iso2"].strip().upper(),
                "iso3": row["iso3"].strip().upper(),
                "name": row["name"].strip(),
                "region": row["region"].strip(),
            }
            for row in csv.DictReader(handle)
        ]
    with commodities_path.open(newline="", encoding="utf-8") as handle:
        commodities = [
            {
                "hs_code": row["hs_code"].strip(),
                "description": row["description"].strip(),
                "chapter": row["chapter"].strip().zfill(2),
            }
            for row in csv.DictReader(handle)
        ]
    for row in countries:
        if len(row["iso2"]) != 2 or len(row["iso3"]) != 3:
            raise ValueError(f"invalid ISO code in {countries_path}: {row}")
    for row in commodities:
        if not row["hs_code"].isdigit():
            raise ValueError(f"invalid HS code in {commodities_path}: {row}")
    upsert_rows(session, Country.__table__, countries, "iso2")
    upsert_rows(session, Commodity.__table__, commodities, "hs_code")
    session.commit()
    return len(countries), len(commodities)


def parse_flow_row(
    raw: dict[str, str],
    *,
    valid_countries: set[str],
    valid_commodities: set[str],
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        year = int(raw["year"])
        month = int(raw["month"])
        reporter = raw["reporter_iso"].strip().upper()
        partner = raw["partner_iso"].strip().upper()
        flow = raw["flow"].strip().upper()
        hs_code = raw["hs_code"].strip()
        value = Decimal(raw["value_usd"])
        quantity_raw = (raw.get("quantity") or "").strip()
        quantity = Decimal(quantity_raw) if quantity_raw else None
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        return None, f"row {raw}: unparseable value ({exc})"

    if not 1900 <= year <= 2100:
        return None, f"row {raw}: year out of range"
    if not 1 <= month <= 12:
        return None, f"row {raw}: month out of range"
    if reporter not in valid_countries or partner not in valid_countries:
        return None, f"row {raw}: unknown reporter/partner ISO3"
    if reporter == partner:
        return None, f"row {raw}: reporter and partner must differ"
    if flow not in {"EXPORT", "IMPORT"}:
        return None, f"row {raw}: invalid flow"
    if hs_code not in valid_commodities:
        return None, f"row {raw}: unknown HS code"
    if value <= 0 or value > MAX_VALUE:
        return None, f"row {raw}: value_usd must be positive and bounded"
    if quantity is not None and (quantity < 0 or quantity > MAX_VALUE):
        return None, f"row {raw}: quantity must be non-negative and bounded"
    unit = (raw.get("quantity_unit") or "").strip() or None
    if unit and len(unit) > 16:
        return None, f"row {raw}: quantity_unit too long"
    return (
        {
            "year": year,
            "month": month,
            "reporter_iso": reporter,
            "partner_iso": partner,
            "flow": flow,
            "hs_code": hs_code,
            "value_usd": value,
            "quantity": quantity,
            "quantity_unit": unit,
            "created_at": datetime.now(UTC),
        },
        None,
    )


def _fact_insert(session: Session, rows: list[dict[str, Any]]) -> Any:
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        stmt = pg_insert(TradeFlow.__table__).values(rows)
    elif dialect == "sqlite":
        stmt = sqlite_insert(TradeFlow.__table__).values(rows)
    else:  # pragma: no cover
        return session.execute(insert(TradeFlow.__table__).values(rows))
    return session.execute(stmt.on_conflict_do_nothing(index_elements=UNIQUE_COLUMNS))


def load_trade_flows(
    session_factory: sessionmaker[Session],
    csv_path: Path = FLOWS_PATH,
    *,
    batch_size: int = 1000,
    strict: bool = False,
    max_errors: int = 25,
    source: str | None = None,
) -> LoadResult:
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    csv_path = Path(csv_path)
    source = source or str(csv_path)
    checksum = sha256_file(csv_path)

    with session_factory() as session:
        valid_countries = set(session.scalars(select(Country.iso3)).all())
        valid_commodities = set(session.scalars(select(Commodity.hs_code)).all())
        run = IngestionRun(
            source=source,
            file_checksum=checksum,
            row_count=0,
            loaded_count=0,
            skipped_count=0,
            status="RUNNING",
            started_at=datetime.now(UTC),
        )
        session.add(run)
        session.commit()
        run_id = run.id

    rows_seen = loaded = rejected = 0
    errors: list[str] = []
    batch: list[dict[str, Any]] = []
    try:
        with session_factory() as session, csv_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            expected = {
                "year",
                "month",
                "reporter_iso",
                "partner_iso",
                "flow",
                "hs_code",
                "value_usd",
            }
            if not expected.issubset(set(reader.fieldnames or [])):
                missing = expected - set(reader.fieldnames or [])
                raise ValueError(f"CSV missing required columns: {sorted(missing)}")
            for raw in reader:
                rows_seen += 1
                parsed, error = parse_flow_row(
                    raw,
                    valid_countries=valid_countries,
                    valid_commodities=valid_commodities,
                )
                if error:
                    rejected += 1
                    if len(errors) < max_errors:
                        errors.append(error)
                    if strict:
                        raise ValueError(error)
                    continue
                batch.append(parsed)  # type: ignore[arg-type]
                if len(batch) >= batch_size:
                    result = _fact_insert(session, batch)
                    inserted = result.rowcount if result.rowcount and result.rowcount > 0 else 0
                    loaded += inserted
                    session.commit()
                    batch = []
            if batch:
                result = _fact_insert(session, batch)
                inserted = result.rowcount if result.rowcount and result.rowcount > 0 else 0
                loaded += inserted
                session.commit()

        skipped = max(0, (rows_seen - rejected) - loaded)
        with session_factory() as session:
            run = session.get(IngestionRun, run_id)
            if run is None:  # pragma: no cover
                raise RuntimeError("ingestion run disappeared")
            run.row_count = rows_seen
            run.loaded_count = loaded
            run.skipped_count = skipped
            run.status = "SUCCESS"
            run.loaded_at = datetime.now(UTC)
            if errors:
                run.error_message = " | ".join(errors)[:1024]
            session.commit()
        return LoadResult(
            ingestion_run_id=run_id,
            source=source,
            checksum=checksum,
            rows_seen=rows_seen,
            loaded=loaded,
            skipped_duplicates=skipped,
            rejected_invalid=rejected,
            errors=errors,
        )
    except Exception as exc:
        with session_factory() as session:
            run = session.get(IngestionRun, run_id)
            if run is not None:
                run.row_count = rows_seen
                run.loaded_count = loaded
                run.skipped_count = 0
                run.status = "FAILED"
                run.loaded_at = datetime.now(UTC)
                run.error_message = str(exc)[:1024]
                session.commit()
        raise


def create_schema(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        from sqlalchemy.orm import Session as PlainSession

        with PlainSession(bind=connection) as session:
            ensure_views(session, engine.dialect.name)


def build_cli_engine(database_url: str | None) -> tuple[Engine, sessionmaker[Session]]:
    settings = get_settings() if not database_url else Settings(database_url=database_url)
    if database_url:
        settings = settings.model_copy(update={"database_url": database_url})
    engine = build_engine(settings)
    return engine, build_sessionmaker(engine)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load TradeNexus CSV data")
    parser.add_argument("--csv", type=Path, default=FLOWS_PATH)
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--create-schema", action="store_true", help="create tables/views if missing")
    parser.add_argument("--skip-reference", action="store_true")
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args(argv)

    engine, session_factory = build_cli_engine(args.database_url)
    if args.create_schema:
        create_schema(engine)
    with session_factory() as session:
        has_countries = session.scalar(select(func.count()).select_from(Country)) or 0
    if not args.skip_reference:
        with session_factory() as session:
            countries, commodities = load_reference_data(session)
        print(f"reference loaded: countries={countries} commodities={commodities}")
    elif not has_countries:
        print("error: reference tables are empty; run without --skip-reference", file=sys.stderr)
        return 2

    result = load_trade_flows(
        session_factory,
        args.csv,
        batch_size=args.batch_size,
        strict=args.strict,
        source=str(args.csv),
    )
    print(f"ingestion_run_id={result.ingestion_run_id}")
    print(f"checksum={result.checksum}")
    print(f"rows_seen={result.rows_seen}")
    print(f"loaded={result.loaded}")
    print(f"skipped_duplicates={result.skipped_duplicates}")
    print(f"rejected_invalid={result.rejected_invalid}")
    for error in result.errors:
        print(f"rejected: {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
