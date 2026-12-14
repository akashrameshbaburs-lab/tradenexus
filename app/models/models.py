from __future__ import annotations
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import String, Integer, DateTime, Date, ForeignKey, Numeric, UniqueConstraint, Index, Text, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base

def utcnow(): return datetime.utcnow()

class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(500))
    role: Mapped[str] = mapped_column(String(20), index=True)  # ADMIN ANALYST
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class Country(Base):
    __tablename__ = 'countries'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(3), unique=True, index=True)  # ISO-like
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    region: Mapped[str] = mapped_column(String(80), index=True)

class HsCode(Base):
    __tablename__ = 'hs_codes'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(300))
    sector: Mapped[str] = mapped_column(String(120), index=True)

class TradeRecord(Base):
    __tablename__ = 'trade_records'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)  # 1-12
    reporter_id: Mapped[int] = mapped_column(ForeignKey('countries.id'), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey('countries.id'), index=True)
    hs_code_id: Mapped[int] = mapped_column(ForeignKey('hs_codes.id'), index=True)
    flow: Mapped[str] = mapped_column(String(10), index=True)  # EXPORT IMPORT
    trade_value_usd: Mapped[Decimal] = mapped_column(Numeric(18,2))
    quantity_kg: Mapped[Decimal] = mapped_column(Numeric(18,3), default=Decimal('0'))
    source: Mapped[str] = mapped_column(String(60), default='synthetic_comtrade_v1')
    batch_id: Mapped[str] = mapped_column(String(60), index=True, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (
        UniqueConstraint('year','month','reporter_id','partner_id','hs_code_id','flow','batch_id', name='uq_trade_record'),
        Index('ix_trade_year_reporter_flow','year','reporter_id','flow'),
        Index('ix_trade_year_hs','year','hs_code_id'),
    )

class IngestionJob(Base):
    __tablename__ = 'ingestion_jobs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    source_name: Mapped[str] = mapped_column(String(120))
    source_url: Mapped[str] = mapped_column(String(500), default='')
    schema_name: Mapped[str] = mapped_column(String(120), default='comtrade_like_v1')
    notes: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(20), default='PENDING')  # PENDING RUNNING SUCCESS FAILED
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    rows_inserted: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class AuditLog(Base):
    __tablename__ = 'audit_logs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(50))
    details: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
