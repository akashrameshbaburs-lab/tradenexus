from __future__ import annotations
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models.models import Country, HsCode, TradeRecord, IngestionJob

REQUIRED = {'year','month','reporter_code','partner_code','hs_code','flow','trade_value_usd','quantity_kg'}

def _get_or_create_country(db: Session, code: str, cache: dict) -> Country:
    code = code.upper().strip()
    if code in cache: return cache[code]
    row = db.execute(select(Country).where(Country.code==code)).scalar_one_or_none()
    if not row:
        row = Country(code=code, name=code, region='Unknown')
        db.add(row); db.flush()
    cache[code]=row
    return row

def _get_or_create_hs(db: Session, code: str, cache: dict) -> HsCode:
    code = code.strip()
    if code in cache: return cache[code]
    row = db.execute(select(HsCode).where(HsCode.code==code)).scalar_one_or_none()
    if not row:
        row = HsCode(code=code, description=f'HS {code}', sector='Unclassified')
        db.add(row); db.flush()
    cache[code]=row
    return row

def ingest_records(db: Session, *, source_name: str, source_url: str, notes: str, records: list[dict], actor_user_id: int | None) -> dict:
    batch_id = 'batch_' + uuid.uuid4().hex[:12]
    job = IngestionJob(batch_id=batch_id, source_name=source_name, source_url=source_url, notes=notes, status='RUNNING', started_at=datetime.utcnow(), rows_read=len(records))
    db.add(job); db.flush()
    country_cache: dict[str, Country] = {}
    hs_cache: dict[str, HsCode] = {}
    inserted = 0
    rejected = 0
    errors: list[str] = []
    seen = set()
    for idx, r in enumerate(records):
        try:
            missing = REQUIRED - set(r.keys())
            if missing: raise ValueError(f'missing {sorted(missing)}')
            year = int(r['year']); month = int(r['month'])
            if month < 1 or month > 12: raise ValueError('month out of range')
            flow = str(r['flow']).upper().strip()
            if flow not in ('EXPORT','IMPORT'): raise ValueError('invalid flow')
            reporter = _get_or_create_country(db, str(r['reporter_code']), country_cache)
            partner = _get_or_create_country(db, str(r['partner_code']), country_cache)
            if reporter.id == partner.id: raise ValueError('reporter and partner must differ')
            hs = _get_or_create_hs(db, str(r['hs_code']), hs_cache)
            val = Decimal(str(r['trade_value_usd']))
            qty = Decimal(str(r['quantity_kg']))
            if val < 0 or qty < 0: raise ValueError('negative value')
            key = (year,month,reporter.id,partner.id,hs.id,flow,batch_id)
            if key in seen: raise ValueError('duplicate row in batch')
            seen.add(key)
            with db.begin_nested():
                rec = TradeRecord(year=year, month=month, reporter_id=reporter.id, partner_id=partner.id, hs_code_id=hs.id, flow=flow,
                                  trade_value_usd=val, quantity_kg=qty, source='synthetic_comtrade_v1', batch_id=batch_id)
                db.add(rec)
                db.flush()
            inserted += 1
        except Exception as e:
            rejected += 1
            if len(errors) < 20: errors.append(f'row {idx}: {type(e).__name__}: {e}')
    job = db.execute(select(IngestionJob).where(IngestionJob.batch_id==batch_id)).scalar_one()
    job.rows_inserted = inserted
    job.rows_rejected = rejected
    job.status = 'SUCCESS' if inserted > 0 else 'FAILED'
    job.finished_at = datetime.utcnow()
    job.error = '; '.join(errors)[:1000]
    db.flush()
    return {'batch_id': batch_id, 'status': job.status, 'rows_read': len(records), 'rows_inserted': inserted, 'rows_rejected': rejected, 'errors': errors}
