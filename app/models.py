"""SQLAlchemy ORM models for TradeNexus."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# BigInteger primary keys need an exact INTEGER type on SQLite for autoincrement.
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Country(Base):
    __tablename__ = "countries"

    iso2: Mapped[str] = mapped_column(String(2), primary_key=True)
    iso3: Mapped[str] = mapped_column(String(3), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("length(iso2) = 2", name="ck_countries_iso2_len"),
        CheckConstraint("length(iso3) = 3", name="ck_countries_iso3_len"),
    )


class Commodity(Base):
    __tablename__ = "commodities"

    hs_code: Mapped[str] = mapped_column(String(6), primary_key=True)
    description: Mapped[str] = mapped_column(String(256), nullable=False)
    chapter: Mapped[str] = mapped_column(String(2), nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("length(hs_code) >= 2", name="ck_commodities_hs_len"),
    )


class TradeFlow(Base):
    __tablename__ = "trade_flows"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    reporter_iso: Mapped[str] = mapped_column(
        String(3), ForeignKey("countries.iso3", ondelete="RESTRICT"), nullable=False
    )
    partner_iso: Mapped[str] = mapped_column(
        String(3), ForeignKey("countries.iso3", ondelete="RESTRICT"), nullable=False
    )
    flow: Mapped[str] = mapped_column(String(6), nullable=False)
    hs_code: Mapped[str] = mapped_column(
        String(6), ForeignKey("commodities.hs_code", ondelete="RESTRICT"), nullable=False
    )
    value_usd: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    quantity: Mapped[float | None] = mapped_column(Numeric(18, 3), nullable=True)
    quantity_unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    reporter: Mapped[Country] = relationship(foreign_keys=[reporter_iso], lazy="joined")
    partner: Mapped[Country] = relationship(foreign_keys=[partner_iso], lazy="joined")
    commodity: Mapped[Commodity] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint(
            "year",
            "month",
            "reporter_iso",
            "partner_iso",
            "flow",
            "hs_code",
            name="uq_trade_flows_dims",
        ),
        CheckConstraint("flow IN ('EXPORT','IMPORT')", name="ck_trade_flows_flow"),
        CheckConstraint("year BETWEEN 1900 AND 2100", name="ck_trade_flows_year"),
        CheckConstraint("month BETWEEN 1 AND 12", name="ck_trade_flows_month"),
        CheckConstraint("value_usd > 0", name="ck_trade_flows_value_positive"),
        CheckConstraint("quantity IS NULL OR quantity >= 0", name="ck_trade_flows_qty"),
        Index("ix_trade_flows_reporter_year_flow", "reporter_iso", "year", "flow"),
        Index("ix_trade_flows_partner_year", "partner_iso", "year"),
        Index("ix_trade_flows_hs_year", "hs_code", "year"),
        Index("ix_trade_flows_year_month", "year", "month"),
        Index("ix_trade_flows_reporter_year_flow_partner", "reporter_iso", "year", "flow", "partner_iso"),
        Index("ix_trade_flows_reporter_year_flow_hs", "reporter_iso", "year", "flow", "hs_code"),
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(256), nullable=False)
    file_checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    loaded_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING")
    error_message: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING','SUCCESS','FAILED')", name="ck_ingestion_runs_status"
        ),
        Index("ix_ingestion_runs_loaded_at", "loaded_at"),
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="ANALYST")
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        CheckConstraint("role IN ('ANALYST','ADMIN')", name="ck_users_role"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource: Mapped[str | None] = mapped_column(String(256), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),)
