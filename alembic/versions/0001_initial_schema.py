"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-14
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

PARTNER_VIEW_SQL = """
CREATE MATERIALIZED VIEW mv_partner_year_flow AS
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

PARTNER_VIEW_INDEX_SQL = """
CREATE UNIQUE INDEX ux_mv_partner_year_flow
ON mv_partner_year_flow (year, reporter_iso, partner_iso, flow)
"""

COMMODITY_VIEW_SQL = """
CREATE MATERIALIZED VIEW mv_commodity_year AS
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

COMMODITY_VIEW_INDEX_SQL = """
CREATE UNIQUE INDEX ux_mv_commodity_year
ON mv_commodity_year (year, reporter_iso, flow, hs_code)
"""

SQLITE_PARTNER_TABLE = """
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
"""

SQLITE_COMMODITY_TABLE = """
CREATE TABLE IF NOT EXISTS mv_commodity_year (
    year INTEGER NOT NULL,
    reporter_iso TEXT NOT NULL,
    flow TEXT NOT NULL,
    hs_code TEXT NOT NULL,
    total_value_usd NUMERIC NOT NULL,
    flow_count INTEGER NOT NULL,
    PRIMARY KEY (year, reporter_iso, flow, hs_code)
)
"""


def upgrade() -> None:
    op.create_table(
        "countries",
        sa.Column("iso2", sa.String(length=2), nullable=False),
        sa.Column("iso3", sa.String(length=3), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.CheckConstraint("length(iso2) = 2", name="ck_countries_iso2_len"),
        sa.CheckConstraint("length(iso3) = 3", name="ck_countries_iso3_len"),
        sa.PrimaryKeyConstraint("iso2"),
        sa.UniqueConstraint("iso3"),
    )
    op.create_index("ix_countries_iso3", "countries", ["iso3"], unique=True)
    op.create_index("ix_countries_region", "countries", ["region"], unique=False)

    op.create_table(
        "commodities",
        sa.Column("hs_code", sa.String(length=6), nullable=False),
        sa.Column("description", sa.String(length=256), nullable=False),
        sa.Column("chapter", sa.String(length=2), nullable=False),
        sa.CheckConstraint("length(hs_code) >= 2", name="ck_commodities_hs_len"),
        sa.PrimaryKeyConstraint("hs_code"),
    )
    op.create_index("ix_commodities_chapter", "commodities", ["chapter"], unique=False)

    op.create_table(
        "trade_flows",
        sa.Column("id", BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("reporter_iso", sa.String(length=3), nullable=False),
        sa.Column("partner_iso", sa.String(length=3), nullable=False),
        sa.Column("flow", sa.String(length=6), nullable=False),
        sa.Column("hs_code", sa.String(length=6), nullable=False),
        sa.Column("value_usd", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=18, scale=3), nullable=True),
        sa.Column("quantity_unit", sa.String(length=16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("flow IN ('EXPORT','IMPORT')", name="ck_trade_flows_flow"),
        sa.CheckConstraint("year BETWEEN 1900 AND 2100", name="ck_trade_flows_year"),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name="ck_trade_flows_month"),
        sa.CheckConstraint("value_usd > 0", name="ck_trade_flows_value_positive"),
        sa.CheckConstraint("quantity IS NULL OR quantity >= 0", name="ck_trade_flows_qty"),
        sa.ForeignKeyConstraint(["hs_code"], ["commodities.hs_code"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["partner_iso"], ["countries.iso3"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reporter_iso"], ["countries.iso3"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "year",
            "month",
            "reporter_iso",
            "partner_iso",
            "flow",
            "hs_code",
            name="uq_trade_flows_dims",
        ),
    )
    op.create_index("ix_trade_flows_reporter_year_flow", "trade_flows", ["reporter_iso", "year", "flow"])
    op.create_index("ix_trade_flows_partner_year", "trade_flows", ["partner_iso", "year"])
    op.create_index("ix_trade_flows_hs_year", "trade_flows", ["hs_code", "year"])
    op.create_index("ix_trade_flows_year_month", "trade_flows", ["year", "month"])
    op.create_index(
        "ix_trade_flows_reporter_year_flow_partner",
        "trade_flows",
        ["reporter_iso", "year", "flow", "partner_iso"],
    )
    op.create_index(
        "ix_trade_flows_reporter_year_flow_hs",
        "trade_flows",
        ["reporter_iso", "year", "flow", "hs_code"],
    )

    op.create_table(
        "ingestion_runs",
        sa.Column("id", BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column("source", sa.String(length=256), nullable=False),
        sa.Column("file_checksum", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("loaded_count", sa.Integer(), nullable=False),
        sa.Column("skipped_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_message", sa.String(length=1024), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('RUNNING','SUCCESS','FAILED')", name="ck_ingestion_runs_status"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ingestion_runs_file_checksum", "ingestion_runs", ["file_checksum"])
    op.create_index("ix_ingestion_runs_loaded_at", "ingestion_runs", ["loaded_at"])

    op.create_table(
        "users",
        sa.Column("id", BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=256), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('ANALYST','ADMIN')", name="ck_users_role"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "audit_logs",
        sa.Column("id", BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource", sa.String(length=256), nullable=True),
        sa.Column("detail", sa.String(length=1024), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_actor_created", "audit_logs", ["actor_user_id", "created_at"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(PARTNER_VIEW_SQL)
        op.execute(PARTNER_VIEW_INDEX_SQL)
        op.execute(COMMODITY_VIEW_SQL)
        op.execute(COMMODITY_VIEW_INDEX_SQL)
    else:
        op.execute(SQLITE_PARTNER_TABLE)
        op.execute(SQLITE_COMMODITY_TABLE)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_commodity_year")
        op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_partner_year_flow")
    else:
        op.execute("DROP TABLE IF EXISTS mv_commodity_year")
        op.execute("DROP TABLE IF EXISTS mv_partner_year_flow")

    op.drop_index("ix_audit_logs_actor_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
    op.drop_index("ix_ingestion_runs_loaded_at", table_name="ingestion_runs")
    op.drop_index("ix_ingestion_runs_file_checksum", table_name="ingestion_runs")
    op.drop_table("ingestion_runs")
    op.drop_index("ix_trade_flows_reporter_year_flow_hs", table_name="trade_flows")
    op.drop_index("ix_trade_flows_reporter_year_flow_partner", table_name="trade_flows")
    op.drop_index("ix_trade_flows_year_month", table_name="trade_flows")
    op.drop_index("ix_trade_flows_hs_year", table_name="trade_flows")
    op.drop_index("ix_trade_flows_partner_year", table_name="trade_flows")
    op.drop_index("ix_trade_flows_reporter_year_flow", table_name="trade_flows")
    op.drop_table("trade_flows")
    op.drop_index("ix_commodities_chapter", table_name="commodities")
    op.drop_table("commodities")
    op.drop_index("ix_countries_region", table_name="countries")
    op.drop_index("ix_countries_iso3", table_name="countries")
    op.drop_table("countries")
