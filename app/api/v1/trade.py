from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import select, func, desc
from app.db.session import get_db
from app.api.deps import require_roles
from app.models.models import Country, HsCode, TradeRecord, IngestionJob
from app.schemas.schemas import CountryOut, HsOut, IngestRequest, IngestResult, JobOut, PageOut, PageMeta
from app.services.common import paginate, audit
from app.services.ingest import ingest_records
from app.core.errors import AppError

router = APIRouter(tags=['trade'])

@router.get('/countries', response_model=list[CountryOut])
def list_countries(region: str | None = None, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    stmt = select(Country)
    if region: stmt = stmt.where(Country.region == region)
    return db.execute(stmt.order_by(Country.name)).scalars().all()

@router.get('/hs-codes', response_model=PageOut)
def list_hs(page:int=1, page_size:int=20, sector: str | None=None, q: str | None=None, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    stmt = select(HsCode)
    if sector: stmt = stmt.where(HsCode.sector == sector)
    if q:
        like=f"%{q}%"; stmt = stmt.where((HsCode.code.ilike(like)) | (HsCode.description.ilike(like)))
    stmt = stmt.order_by(HsCode.code)
    items, meta = paginate(stmt, db, page, page_size)
    return PageOut(items=[HsOut.model_validate(i).model_dump() for i in items], meta=PageMeta(**meta))

@router.post('/ingest', response_model=IngestResult, status_code=201)
def ingest(payload: IngestRequest, db: Session = Depends(get_db), user=Depends(require_roles('ADMIN'))):
    result = ingest_records(db, source_name=payload.source_name, source_url=payload.source_url, notes=payload.notes, records=[r.model_dump() for r in payload.records], actor_user_id=user.id)
    audit(db, user.id, 'trade.ingest', 'ingestion_job', result['batch_id'], f"inserted={result['rows_inserted']} rejected={result['rows_rejected']}")
    return result

@router.get('/ingest/jobs', response_model=PageOut)
def list_jobs(page:int=1, page_size:int=20, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    stmt = select(IngestionJob).order_by(desc(IngestionJob.created_at))
    items, meta = paginate(stmt, db, page, page_size)
    return PageOut(items=[JobOut.model_validate(i).model_dump(mode='json') for i in items], meta=PageMeta(**meta))

@router.get('/ingest/jobs/{batch_id}', response_model=JobOut)
def get_job(batch_id: str, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    job = db.execute(select(IngestionJob).where(IngestionJob.batch_id==batch_id)).scalar_one_or_none()
    if not job: raise AppError(404,'not_found','Ingestion job not found')
    return job

@router.get('/trade-records', response_model=PageOut)
def list_trade_records(page:int=1, page_size:int=20, year:int|None=None, flow:str|None=None, reporter:str|None=None, partner:str|None=None, hs:str|None=None, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    stmt = select(TradeRecord, Country.code.label('reporter_code'), HsCode.code.label('hs'))
    stmt = stmt.join(Country, Country.id==TradeRecord.reporter_id).join(HsCode, HsCode.id==TradeRecord.hs_code_id)
    if year: stmt = stmt.where(TradeRecord.year==year)
    if flow: stmt = stmt.where(TradeRecord.flow==flow.upper())
    if hs: stmt = stmt.where(HsCode.code==hs)
    if reporter: stmt = stmt.where(Country.code==reporter.upper())
    if partner:
        p = db.execute(select(Country).where(Country.code==partner.upper())).scalar_one_or_none()
        if p: stmt = stmt.where(TradeRecord.partner_id==p.id)
        else: return PageOut(items=[], meta=PageMeta(page=page,page_size=page_size,total=0))
    stmt = stmt.order_by(desc(TradeRecord.year), desc(TradeRecord.month), desc(TradeRecord.trade_value_usd))
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalar(count_stmt) or 0
    rows = db.execute(stmt.offset((max(1,page)-1)*max(1,min(100,page_size))).limit(max(1,min(100,page_size)))).all()
    items = []
    for rec, reporter_code, hs_code in rows:
        items.append({'id':rec.id,'year':rec.year,'month':rec.month,'reporter_code':reporter_code,'partner_id':rec.partner_id,'hs_code':hs_code,'flow':rec.flow,'trade_value_usd':str(rec.trade_value_usd),'quantity_kg':str(rec.quantity_kg),'batch_id':rec.batch_id})
    return PageOut(items=items, meta=PageMeta(page=max(1,page),page_size=max(1,min(100,page_size)),total=int(total)))
