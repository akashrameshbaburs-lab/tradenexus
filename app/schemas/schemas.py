from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, EmailStr, Field, ConfigDict

class TokenOut(BaseModel):
    access_token: str
    token_type: str = 'bearer'
class LoginIn(BaseModel):
    email: EmailStr
    password: str
class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern='^(ADMIN|ANALYST)$')
class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int; email: EmailStr; full_name: str; role: str; is_active: bool; created_at: datetime

class CountryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int; code: str; name: str; region: str
class HsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int; code: str; description: str; sector: str

class TradeRecordIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    reporter_code: str = Field(min_length=2, max_length=3)
    partner_code: str = Field(min_length=2, max_length=3)
    hs_code: str = Field(min_length=2, max_length=10)
    flow: str = Field(pattern='^(EXPORT|IMPORT)$')
    trade_value_usd: Decimal = Field(ge=0)
    quantity_kg: Decimal = Field(ge=0)

class IngestRequest(BaseModel):
    source_name: str = Field(min_length=2, max_length=120)
    source_url: str = ''
    notes: str = ''
    records: list[TradeRecordIn] = Field(min_length=1, max_length=5000)

class IngestResult(BaseModel):
    batch_id: str
    status: str
    rows_read: int
    rows_inserted: int
    rows_rejected: int
    errors: list[str] = []

class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int; batch_id: str; source_name: str; source_url: str; schema_name: str; status: str
    rows_read: int; rows_inserted: int; rows_rejected: int; notes: str; error: str
    started_at: datetime | None; finished_at: datetime | None; created_at: datetime

class PageMeta(BaseModel):
    page: int; page_size: int; total: int
class PageOut(BaseModel):
    items: list; meta: PageMeta
