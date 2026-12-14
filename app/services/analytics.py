"""SQL-backed trade analytics.

Every aggregate below is computed by the database with GROUP BY / window
functions. Python is only used for numeric formatting, CAGR (two endpoint
values) and threshold labels.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Country
from app.schemas import (
    CachedRankingItem,
    CachedRankingResponse,
    CommodityMixItem,
    CommodityMixResponse,
    ConcentrationPartner,
    ConcentrationResponse,
    FlowType,
    GrowthPoint,
    GrowthResponse,
    MonthlyBalance,
    OpportunityCounts,
    OpportunityItem,
    OpportunitiesResponse,
    TopPartnerItem,
    TopPartnersResponse,
    TradeBalanceResponse,
)
from app.views import view_backend


def _f(value: Any, digits: int = 2) -> float:
    if value is None:
        return 0.0
    return round(float(value), digits)


def ensure_country(db: Session, iso3: str) -> Country:
    iso = iso3.upper()
    country = db.scalar(select(Country).where(Country.iso3 == iso))
    if country is None:
        raise AppError(404, "UNKNOWN_COUNTRY", f"Country {iso} is not in the reference table")
    return country


def ensure_partner(db: Session, iso3: str) -> Country:
    return ensure_country(db, iso3)


def top_partners(
    db: Session, *, reporter: str, year: int, flow: FlowType, limit: int
) -> TopPartnersResponse:
    ensure_country(db, reporter)
    sql = text(
        """
        WITH base AS (
            SELECT
                f.partner_iso,
                c.name AS partner_name,
                c.region AS region,
                SUM(f.value_usd) AS total_value_usd,
                SUM(f.quantity) AS total_quantity,
                COUNT(*) AS flow_count
            FROM trade_flows f
            JOIN countries c ON c.iso3 = f.partner_iso
            WHERE f.reporter_iso = :reporter
              AND f.year = :year
              AND f.flow = :flow
            GROUP BY f.partner_iso, c.name, c.region
        ),
        ranked AS (
            SELECT
                base.*,
                SUM(base.total_value_usd) OVER () AS grand_total,
                COUNT(*) OVER () AS partner_count,
                RANK() OVER (ORDER BY base.total_value_usd DESC) AS partner_rank
            FROM base
        )
        SELECT * FROM ranked ORDER BY partner_rank, partner_iso LIMIT :limit
        """
    )
    rows = db.execute(
        sql, {"reporter": reporter.upper(), "year": year, "flow": flow, "limit": limit}
    ).mappings().all()
    total = _f(rows[0]["grand_total"]) if rows else 0.0
    partner_count = int(rows[0]["partner_count"]) if rows else 0
    items = [
        TopPartnerItem(
            rank=int(row["partner_rank"]),
            partner_iso=row["partner_iso"],
            partner_name=row["partner_name"],
            region=row["region"],
            total_value_usd=_f(row["total_value_usd"]),
            total_quantity=(
                _f(row["total_quantity"], 3) if row["total_quantity"] is not None else None
            ),
            flow_count=int(row["flow_count"]),
            share_pct=_f(float(row["total_value_usd"]) * 100.0 / total) if total else 0.0,
        )
        for row in rows
    ]
    return TopPartnersResponse(
        reporter=reporter.upper(),
        year=year,
        flow=flow,
        total_value_usd=total,
        partner_count=partner_count,
        limit=limit,
        items=items,
    )


def trade_balance(db: Session, *, reporter: str, year: int) -> TradeBalanceResponse:
    ensure_country(db, reporter)
    reporter = reporter.upper()
    totals = db.execute(
        text(
            """
            SELECT flow, SUM(value_usd) AS total
            FROM trade_flows
            WHERE reporter_iso = :reporter AND year = :year
            GROUP BY flow
            """
        ),
        {"reporter": reporter, "year": year},
    ).mappings().all()
    by_flow = {row["flow"]: _f(row["total"]) for row in totals}
    exports = by_flow.get("EXPORT", 0.0)
    imports = by_flow.get("IMPORT", 0.0)
    balance = round(exports - imports, 2)
    status = "SURPLUS" if balance > 0 else "DEFICIT" if balance < 0 else "BALANCED"

    monthly_rows = db.execute(
        text(
            """
            SELECT month, flow, SUM(value_usd) AS total
            FROM trade_flows
            WHERE reporter_iso = :reporter AND year = :year
            GROUP BY month, flow
            ORDER BY month
            """
        ),
        {"reporter": reporter, "year": year},
    ).mappings().all()
    monthly_map: dict[int, dict[str, float]] = {m: {"EXPORT": 0.0, "IMPORT": 0.0} for m in range(1, 13)}
    for row in monthly_rows:
        monthly_map[int(row["month"])][row["flow"]] = _f(row["total"])
    monthly = [
        MonthlyBalance(
            month=month,
            exports_usd=values["EXPORT"],
            imports_usd=values["IMPORT"],
            balance_usd=round(values["EXPORT"] - values["IMPORT"], 2),
        )
        for month, values in monthly_map.items()
    ]
    partner_count = int(
        db.execute(
            text(
                """
                SELECT COUNT(DISTINCT partner_iso)
                FROM trade_flows WHERE reporter_iso = :reporter AND year = :year
                """
            ),
            {"reporter": reporter, "year": year},
        ).scalar_one()
    )
    return TradeBalanceResponse(
        reporter=reporter,
        year=year,
        exports_usd=exports,
        imports_usd=imports,
        balance_usd=balance,
        total_trade_usd=round(exports + imports, 2),
        balance_status=status,
        partner_count=partner_count,
        monthly=monthly,
    )


def growth(
    db: Session, *, reporter: str, partner: str | None, flow: FlowType
) -> GrowthResponse:
    ensure_country(db, reporter)
    if partner:
        ensure_partner(db, partner)
    sql = """
        WITH yearly AS (
            SELECT year, SUM(value_usd) AS total_value_usd
            FROM trade_flows
            WHERE reporter_iso = :reporter
              AND flow = :flow
              {partner_filter}
            GROUP BY year
        ),
        lagged AS (
            SELECT
                year,
                total_value_usd,
                LAG(total_value_usd) OVER (ORDER BY year) AS previous_value_usd,
                (total_value_usd - LAG(total_value_usd) OVER (ORDER BY year)) * 100.0
                    / NULLIF(LAG(total_value_usd) OVER (ORDER BY year), 0) AS yoy_pct
            FROM yearly
        )
        SELECT year, total_value_usd, previous_value_usd, yoy_pct
        FROM lagged
        ORDER BY year
    """.format(partner_filter="AND partner_iso = :partner" if partner else "")
    params: dict[str, Any] = {"reporter": reporter.upper(), "flow": flow}
    if partner:
        params["partner"] = partner.upper()
    rows = db.execute(text(sql), params).mappings().all()
    series = [
        GrowthPoint(
            year=int(row["year"]),
            value_usd=_f(row["total_value_usd"]),
            previous_value_usd=(
                _f(row["previous_value_usd"]) if row["previous_value_usd"] is not None else None
            ),
            yoy_pct=_f(row["yoy_pct"]) if row["yoy_pct"] is not None else None,
        )
        for row in rows
    ]
    first_year = series[0].year if series else None
    last_year = series[-1].year if series else None
    first_value = series[0].value_usd if series else 0.0
    last_value = series[-1].value_usd if series else 0.0
    cagr: float | None = None
    total_growth: float | None = None
    if first_year is not None and last_year is not None and last_year > first_year and first_value > 0:
        periods = last_year - first_year
        cagr = round(((last_value / first_value) ** (1.0 / periods) - 1.0) * 100.0, 2)
        total_growth = round((last_value / first_value - 1.0) * 100.0, 2)
    latest_yoy = series[-1].yoy_pct if series else None
    return GrowthResponse(
        reporter=reporter.upper(),
        partner=partner.upper() if partner else None,
        flow=flow,
        first_year=first_year,
        last_year=last_year,
        first_value_usd=first_value,
        last_value_usd=last_value,
        latest_yoy_pct=latest_yoy,
        cagr_pct=cagr,
        total_growth_pct=total_growth,
        years_count=len(series),
        series=series,
    )


def concentration(
    db: Session, *, reporter: str, year: int, flow: FlowType
) -> ConcentrationResponse:
    ensure_country(db, reporter)
    rows = db.execute(
        text(
            """
            WITH partner_values AS (
                SELECT partner_iso, SUM(value_usd) AS value_usd
                FROM trade_flows
                WHERE reporter_iso = :reporter AND year = :year AND flow = :flow
                GROUP BY partner_iso
            ),
            shares AS (
                SELECT
                    partner_iso,
                    value_usd,
                    SUM(value_usd) OVER () AS total_value_usd
                FROM partner_values
            )
            SELECT
                partner_iso,
                value_usd,
                total_value_usd,
                value_usd * 100.0 / NULLIF(total_value_usd, 0) AS share_pct,
                SUM(
                    (value_usd * 100.0 / NULLIF(total_value_usd, 0))
                    * (value_usd * 100.0 / NULLIF(total_value_usd, 0))
                ) OVER () AS hhi,
                COUNT(*) OVER () AS partner_count,
                RANK() OVER (ORDER BY value_usd DESC) AS partner_rank
            FROM shares
            ORDER BY partner_rank, partner_iso
            """
        ),
        {"reporter": reporter.upper(), "year": year, "flow": flow},
    ).mappings().all()
    if not rows:
        return ConcentrationResponse(
            reporter=reporter.upper(),
            year=year,
            flow=flow,
            total_value_usd=0.0,
            partner_count=0,
            hhi=0.0,
            effective_partners=0.0,
            interpretation="DIVERSIFIED",
            top_partners=[],
        )
    total = _f(rows[0]["total_value_usd"])
    hhi = _f(rows[0]["hhi"])
    if hhi < 1500:
        interpretation = "DIVERSIFIED"
    elif hhi <= 2500:
        interpretation = "MODERATELY_CONCENTRATED"
    else:
        interpretation = "HIGHLY_CONCENTRATED"
    return ConcentrationResponse(
        reporter=reporter.upper(),
        year=year,
        flow=flow,
        total_value_usd=total,
        partner_count=int(rows[0]["partner_count"]),
        hhi=hhi,
        effective_partners=round(10000.0 / hhi, 2) if hhi > 0 else 0.0,
        interpretation=interpretation,
        top_partners=[
            ConcentrationPartner(
                rank=int(row["partner_rank"]),
                partner_iso=row["partner_iso"],
                partner_name=row["partner_iso"],
                value_usd=_f(row["value_usd"]),
                share_pct=_f(row["share_pct"]),
            )
            for row in rows[:5]
        ],
    )


def commodity_mix(
    db: Session, *, reporter: str, year: int, flow: FlowType, limit: int
) -> CommodityMixResponse:
    ensure_country(db, reporter)
    rows = db.execute(
        text(
            """
            WITH base AS (
                SELECT
                    f.hs_code,
                    c.description,
                    c.chapter,
                    SUM(f.value_usd) AS value_usd,
                    COUNT(*) AS flow_count
                FROM trade_flows f
                JOIN commodities c ON c.hs_code = f.hs_code
                WHERE f.reporter_iso = :reporter AND f.year = :year AND f.flow = :flow
                GROUP BY f.hs_code, c.description, c.chapter
            ),
            ranked AS (
                SELECT
                    base.*,
                    SUM(base.value_usd) OVER () AS total_value_usd,
                    COUNT(*) OVER () AS commodity_count,
                    ROW_NUMBER() OVER (ORDER BY base.value_usd DESC, base.hs_code) AS commodity_rank,
                    SUM(base.value_usd) OVER (
                        ORDER BY base.value_usd DESC, base.hs_code
                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                    ) AS cumulative_value_usd
                FROM base
            )
            SELECT * FROM ranked ORDER BY commodity_rank LIMIT :limit
            """
        ),
        {"reporter": reporter.upper(), "year": year, "flow": flow, "limit": limit},
    ).mappings().all()
    total = _f(rows[0]["total_value_usd"]) if rows else 0.0
    items = [
        CommodityMixItem(
            rank=int(row["commodity_rank"]),
            hs_code=row["hs_code"],
            description=row["description"],
            chapter=row["chapter"],
            value_usd=_f(row["value_usd"]),
            share_pct=_f(float(row["value_usd"]) * 100.0 / total) if total else 0.0,
            cumulative_share_pct=(
                _f(float(row["cumulative_value_usd"]) * 100.0 / total) if total else 0.0
            ),
            flow_count=int(row["flow_count"]),
        )
        for row in rows
    ]
    return CommodityMixResponse(
        reporter=reporter.upper(),
        year=year,
        flow=flow,
        total_value_usd=total,
        commodity_count=int(rows[0]["commodity_count"]) if rows else 0,
        items=items,
    )


_OPPORTUNITY_CTE = """
    WITH partners AS (
        SELECT partner_iso
        FROM trade_flows
        WHERE reporter_iso = :reporter AND flow = :flow AND year IN (:year, :prev_year)
        GROUP BY partner_iso
    ),
    curr AS (
        SELECT partner_iso, SUM(value_usd) AS value_usd
        FROM trade_flows
        WHERE reporter_iso = :reporter AND flow = :flow AND year = :year
        GROUP BY partner_iso
    ),
    prev AS (
        SELECT partner_iso, SUM(value_usd) AS value_usd
        FROM trade_flows
        WHERE reporter_iso = :reporter AND flow = :flow AND year = :prev_year
        GROUP BY partner_iso
    ),
    base AS (
        SELECT
            p.partner_iso,
            COALESCE(c.value_usd, 0) AS current_value_usd,
            COALESCE(pv.value_usd, 0) AS previous_value_usd,
            COALESCE(c.value_usd, 0) - COALESCE(pv.value_usd, 0) AS delta_usd
        FROM partners p
        LEFT JOIN curr c ON c.partner_iso = p.partner_iso
        LEFT JOIN prev pv ON pv.partner_iso = p.partner_iso
    ),
    scored AS (
        SELECT
            b.partner_iso,
            co.name AS partner_name,
            b.current_value_usd,
            b.previous_value_usd,
            b.delta_usd,
            CASE WHEN b.previous_value_usd > 0
                 THEN (b.current_value_usd - b.previous_value_usd) * 100.0
                      / b.previous_value_usd
            END AS growth_pct,
            CASE WHEN SUM(b.current_value_usd) OVER () > 0
                 THEN b.current_value_usd * 100.0 / SUM(b.current_value_usd) OVER ()
                 ELSE 0
            END AS share_pct
        FROM base b
        JOIN countries co ON co.iso3 = b.partner_iso
    ),
    thresholds AS (
        SELECT
            COALESCE(AVG(growth_pct), 0) AS avg_growth_pct,
            COALESCE(AVG(share_pct), 0) AS avg_share_pct
        FROM scored
        WHERE current_value_usd > 0
    ),
    classified AS (
        SELECT
            s.*,
            t.avg_growth_pct,
            t.avg_share_pct,
            CASE
                WHEN s.current_value_usd > 0 AND s.previous_value_usd = 0 THEN 'NEW'
                WHEN s.growth_pct >= t.avg_growth_pct AND s.share_pct >= t.avg_share_pct THEN 'STAR'
                WHEN s.growth_pct >= t.avg_growth_pct THEN 'EMERGING'
                WHEN s.share_pct >= t.avg_share_pct THEN 'CORE'
                ELSE 'WATCH'
            END AS quadrant
        FROM scored s CROSS JOIN thresholds t
    )
"""


def opportunities(
    db: Session, *, reporter: str, year: int, flow: FlowType, limit: int
) -> OpportunitiesResponse:
    ensure_country(db, reporter)
    params = {
        "reporter": reporter.upper(),
        "year": year,
        "prev_year": year - 1,
        "flow": flow,
    }
    rows = db.execute(
        text(
            _OPPORTUNITY_CTE
            + """
            SELECT * FROM classified
            ORDER BY delta_usd DESC, partner_iso
            LIMIT :limit
            """
        ),
        {**params, "limit": limit},
    ).mappings().all()
    counts_rows = db.execute(
        text(_OPPORTUNITY_CTE + " SELECT quadrant, COUNT(*) AS n FROM classified GROUP BY quadrant"),
        params,
    ).mappings().all()
    counts = OpportunityCounts(**{row["quadrant"]: int(row["n"]) for row in counts_rows})
    total = _f(
        db.execute(
            text(
                """
                SELECT COALESCE(SUM(value_usd), 0)
                FROM trade_flows
                WHERE reporter_iso = :reporter AND year = :year AND flow = :flow
                """
            ),
            {"reporter": reporter.upper(), "year": year, "flow": flow},
        ).scalar_one()
    )
    threshold_growth = _f(rows[0]["avg_growth_pct"]) if rows else 0.0
    threshold_share = _f(rows[0]["avg_share_pct"]) if rows else 0.0
    movers = [
        OpportunityItem(
            partner_iso=row["partner_iso"],
            partner_name=row["partner_name"],
            current_value_usd=_f(row["current_value_usd"]),
            previous_value_usd=_f(row["previous_value_usd"]),
            delta_usd=_f(row["delta_usd"]),
            growth_pct=_f(row["growth_pct"]) if row["growth_pct"] is not None else None,
            share_pct=_f(row["share_pct"]),
            quadrant=row["quadrant"],
        )
        for row in rows
    ]
    return OpportunitiesResponse(
        reporter=reporter.upper(),
        year=year,
        comparison_year=year - 1,
        flow=flow,
        total_value_usd=total,
        growth_threshold_pct=threshold_growth,
        share_threshold_pct=threshold_share,
        counts=counts,
        movers=movers,
    )


def cached_partner_ranking(
    db: Session, *, reporter: str, year: int, flow: FlowType, limit: int
) -> CachedRankingResponse:
    ensure_country(db, reporter)
    rows = db.execute(
        text(
            """
            SELECT
                partner_iso,
                total_value_usd,
                total_quantity,
                flow_count,
                SUM(total_value_usd) OVER () AS grand_total,
                RANK() OVER (ORDER BY total_value_usd DESC) AS partner_rank
            FROM mv_partner_year_flow
            WHERE reporter_iso = :reporter AND year = :year AND flow = :flow
            ORDER BY partner_rank, partner_iso
            LIMIT :limit
            """
        ),
        {"reporter": reporter.upper(), "year": year, "flow": flow, "limit": limit},
    ).mappings().all()
    total = _f(rows[0]["grand_total"]) if rows else 0.0
    backend = view_backend(db.get_bind().dialect.name)
    return CachedRankingResponse(
        backend=backend,
        view="mv_partner_year_flow",
        reporter=reporter.upper(),
        year=year,
        flow=flow,
        total_value_usd=total,
        items=[
            CachedRankingItem(
                rank=int(row["partner_rank"]),
                partner_iso=row["partner_iso"],
                total_value_usd=_f(row["total_value_usd"]),
                total_quantity=(
                    _f(row["total_quantity"], 3) if row["total_quantity"] is not None else None
                ),
                flow_count=int(row["flow_count"]),
                share_pct=(
                    _f(float(row["total_value_usd"]) * 100.0 / total) if total else 0.0
                ),
            )
            for row in rows
        ],
    )
