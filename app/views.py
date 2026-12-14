"""Materialized view definitions and refresh logic.

PostgreSQL uses real materialized views refreshed with REFRESH MATERIALIZED VIEW
(CONCURRENTLY where a unique index exists). SQLite has no materialized views, so
the fallback is a plain table with the same name, rebuilt inside a transaction
with DELETE + INSERT SELECT. The API reads the same object on both backends.
"""

from __future__ import annotations

import time

from sqlalchemy import text
from sqlalchemy.orm import Session

PARTNER_VIEW_DDL = """
SELECT
    year,
    reporter_iso,
    partner_iso,
    flow,
    SUM(value_usd) AS total_value_usd,
    SUM(quantity) AS total_quantity,
    COUNT(*) AS flow_count
FROM trade_flows
GROUP BY year, reporter_iso, partner_iso, flow
"""

COMMODITY_VIEW_DDL = """
SELECT
    year,
    reporter_iso,
    flow,
    hs_code,
    SUM(value_usd) AS total_value_usd,
    COUNT(*) AS flow_count
FROM trade_flows
GROUP BY year, reporter_iso, flow, hs_code
"""

VIEWS = {
    "mv_partner_year_flow": PARTNER_VIEW_DDL,
    "mv_commodity_year": COMMODITY_VIEW_DDL,
}

SQLITE_VIEW_TABLES = {
    "mv_partner_year_flow": """
        CREATE TABLE IF NOT EXISTS mv_partner_year_flow (
            year INTEGER NOT NULL,
            reporter_iso TEXT NOT NULL,
            partner_iso TEXT NOT NULL,
            flow TEXT NOT NULL,
            total_value_usd NUMERIC NOT NULL,
            total_quantity NUMERIC,
            flow_count INTEGER NOT NULL,
            PRIMARY KEY (year, reporter_iso, partner_iso, flow)
        )
    """,
    "mv_commodity_year": """
        CREATE TABLE IF NOT EXISTS mv_commodity_year (
            year INTEGER NOT NULL,
            reporter_iso TEXT NOT NULL,
            flow TEXT NOT NULL,
            hs_code TEXT NOT NULL,
            total_value_usd NUMERIC NOT NULL,
            flow_count INTEGER NOT NULL,
            PRIMARY KEY (year, reporter_iso, flow, hs_code)
        )
    """,
}


def ensure_views(session: Session, dialect: str) -> None:
    """Create view objects if they do not exist (idempotent)."""
    if dialect == "postgresql":
        for name, select_sql in VIEWS.items():
            session.execute(text(f"CREATE MATERIALIZED VIEW IF NOT EXISTS {name} AS {select_sql}"))
            session.execute(
                text(f"CREATE UNIQUE INDEX IF NOT EXISTS ux_{name} ON {name} "
                     "(year, reporter_iso, flow, "
                     + ("partner_iso" if name == "mv_partner_year_flow" else "hs_code")
                     + ")")
            )
            session.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{name}_year ON {name} (year)"))
    else:
        for ddl in SQLITE_VIEW_TABLES.values():
            session.execute(text(ddl))
    session.commit()


def refresh_views(session: Session, dialect: str) -> tuple[list[str], dict[str, int], float]:
    started = time.perf_counter()
    rows: dict[str, int] = {}
    refreshed: list[str] = []
    ensure_views(session, dialect)
    for name, select_sql in VIEWS.items():
        if dialect == "postgresql":
            try:
                session.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {name}"))
            except Exception:
                session.rollback()
                session.execute(text(f"REFRESH MATERIALIZED VIEW {name}"))
        else:
            session.execute(text(f"DELETE FROM {name}"))
            session.execute(text(f"INSERT INTO {name} {select_sql}"))
        rows[name] = int(session.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one())
        refreshed.append(name)
    session.commit()
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    return refreshed, rows, duration_ms


def view_backend(dialect: str) -> str:
    return "postgresql-materialized-view" if dialect == "postgresql" else "sqlite-fallback-table"
