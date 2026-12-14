from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.db.session import get_db
from app.api.deps import require_roles

router = APIRouter(prefix='/analytics', tags=['analytics'])

@router.get('/top-partners')
def top_partners(year: int, reporter: str, flow: str = 'EXPORT', limit: int = 10, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    rows = db.execute(text("""
        SELECT p.code as partner_code, p.name as partner_name, SUM(t.trade_value_usd) as total_value_usd, SUM(t.quantity_kg) as total_qty_kg
        FROM trade_records t
        JOIN countries r ON r.id = t.reporter_id
        JOIN countries p ON p.id = t.partner_id
        WHERE t.year = :year AND r.code = :reporter AND t.flow = :flow
        GROUP BY p.code, p.name
        ORDER BY total_value_usd DESC
        LIMIT :limit
    """), {'year':year,'reporter':reporter.upper(),'flow':flow.upper(),'limit':limit}).mappings().all()
    return [dict(r) | {'total_value_usd': float(r['total_value_usd'] or 0), 'total_qty_kg': float(r['total_qty_kg'] or 0)} for r in rows]

@router.get('/yoy')
def yoy_growth(reporter: str, hs: str, flow: str = 'EXPORT', db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    rows = db.execute(text("""
        SELECT t.year, SUM(t.trade_value_usd) as total_value_usd
        FROM trade_records t
        JOIN countries r ON r.id = t.reporter_id
        JOIN hs_codes h ON h.id = t.hs_code_id
        WHERE r.code = :reporter AND h.code = :hs AND t.flow = :flow
        GROUP BY t.year ORDER BY t.year
    """), {'reporter':reporter.upper(),'hs':hs,'flow':flow.upper()}).mappings().all()
    out = []
    prev = None
    for r in rows:
        val = float(r['total_value_usd'] or 0)
        growth = None if prev is None or prev == 0 else round(((val - prev) / prev) * 100, 2)
        out.append({'year': int(r['year']), 'total_value_usd': val, 'yoy_growth_pct': growth})
        prev = val
    return out

@router.get('/hs-share')
def hs_share(year: int, reporter: str, flow: str = 'EXPORT', limit: int = 10, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    rows = db.execute(text("""
        WITH totals AS (
            SELECT SUM(t.trade_value_usd) as grand_total
            FROM trade_records t JOIN countries r ON r.id=t.reporter_id
            WHERE t.year=:year AND r.code=:reporter AND t.flow=:flow
        ), by_hs AS (
            SELECT h.code as hs_code, h.description, h.sector, SUM(t.trade_value_usd) as total_value_usd
            FROM trade_records t
            JOIN countries r ON r.id=t.reporter_id
            JOIN hs_codes h ON h.id=t.hs_code_id
            WHERE t.year=:year AND r.code=:reporter AND t.flow=:flow
            GROUP BY h.code, h.description, h.sector
        )
        SELECT b.hs_code, b.description, b.sector, b.total_value_usd, t.grand_total
        FROM by_hs b CROSS JOIN totals t
        ORDER BY b.total_value_usd DESC
        LIMIT :limit
    """), {'year':year,'reporter':reporter.upper(),'flow':flow.upper(),'limit':limit}).mappings().all()
    out = []
    for r in rows:
        total = float(r['total_value_usd'] or 0)
        grand = float(r['grand_total'] or 0)
        share = round((total / grand) * 100, 4) if grand else 0.0
        out.append({'hs_code':r['hs_code'],'description':r['description'],'sector':r['sector'],'total_value_usd':total,'share_pct':share})
    return out

@router.get('/anomalies')
def anomalies(year: int, reporter: str, flow: str = 'EXPORT', threshold_pct: float = 50.0, db: Session = Depends(get_db), _=Depends(require_roles('ADMIN','ANALYST'))):
    rows = db.execute(text("""
        WITH yearly AS (
            SELECT p.code as partner_code, h.code as hs_code, t.year, SUM(t.trade_value_usd) as value_usd
            FROM trade_records t
            JOIN countries r ON r.id=t.reporter_id
            JOIN countries p ON p.id=t.partner_id
            JOIN hs_codes h ON h.id=t.hs_code_id
            WHERE r.code=:reporter AND t.flow=:flow AND t.year IN (:year, :prev)
            GROUP BY p.code, h.code, t.year
        ), curr AS (SELECT * FROM yearly WHERE year=:year),
           prev AS (SELECT * FROM yearly WHERE year=:prev)
        SELECT c.partner_code, c.hs_code, c.value_usd as current_value_usd, COALESCE(p.value_usd,0) as prev_value_usd,
               CASE WHEN COALESCE(p.value_usd,0)=0 THEN NULL ELSE ROUND(((c.value_usd - p.value_usd)/p.value_usd)*100,2) END as yoy_pct
        FROM curr c LEFT JOIN prev p ON p.partner_code=c.partner_code AND p.hs_code=c.hs_code
    """), {'reporter':reporter.upper(),'flow':flow.upper(),'year':year,'prev':year-1}).mappings().all()
    out = []
    for r in rows:
        yoy = r['yoy_pct']
        if yoy is None or abs(float(yoy)) >= threshold_pct:
            out.append({'partner_code':r['partner_code'],'hs_code':r['hs_code'],'current_value_usd':float(r['current_value_usd'] or 0),'prev_value_usd':float(r['prev_value_usd'] or 0),'yoy_pct': float(yoy) if yoy is not None else None,'flag':'NEW_OR_SPIKE' if yoy is None else ('SPIKE' if float(yoy) > 0 else 'DROP')})
    out.sort(key=lambda x: abs(x['yoy_pct'] or 999999), reverse=True)
    return out[:100]
