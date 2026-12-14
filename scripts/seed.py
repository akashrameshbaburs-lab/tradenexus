"""Seed TradeNexus with a synthetic sample modeled on the UN Comtrade schema.

The dataset is SYNTHETIC (deterministically generated) for demo/portfolio use.
It mirrors Comtrade-style fields: year, month, reporter, partner, HS code, flow,
trade value (USD), quantity (kg). It is NOT real UN Comtrade data.
"""
import os, random, sys
from decimal import Decimal
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.db.session import SessionLocal, engine
from app.db.base import Base
from app.core.security import hash_password
from app.models.models import User, Country, HsCode, TradeRecord, IngestionJob
from datetime import datetime

random.seed(42)

COUNTRIES = [
    ('IND','India','Asia'), ('USA','United States','Americas'), ('CHN','China','Asia'), ('DEU','Germany','Europe'),
    ('JPN','Japan','Asia'), ('GBR','United Kingdom','Europe'), ('FRA','France','Europe'), ('ARE','United Arab Emirates','Asia'),
    ('SGP','Singapore','Asia'), ('NLD','Netherlands','Europe'), ('KOR','South Korea','Asia'), ('BRA','Brazil','Americas'),
    ('SAU','Saudi Arabia','Asia'), ('AUS','Australia','Oceania'), ('MYS','Malaysia','Asia'), ('VNM','Vietnam','Asia'),
    ('THA','Thailand','Asia'), ('IDN','Indonesia','Asia'), ('ZAF','South Africa','Africa'), ('MEX','Mexico','Americas'),
]
HS = [
    ('271019','Petroleum oils (non-crude)','Mineral fuels'),
    ('851712','Smartphones','Electronics'),
    ('870323','Motor vehicles 1500-3000cc','Automotive'),
    ('300490','Medicaments','Pharmaceuticals'),
    ('710813','Gold, semi-manufactured','Precious metals'),
    ('847130','Portable computers','Electronics'),
    ('854231','Electronic integrated circuits','Electronics'),
    ('100630','Rice, semi/wholly milled','Agriculture'),
    ('020230','Frozen boneless beef','Agriculture'),
    ('720839','Flat-rolled steel coils','Metals'),
    ('640399','Footwear, leather','Consumer goods'),
    ('620443','Women dresses synthetic','Textiles'),
    ('880240','Aircraft >15,000kg','Aerospace'),
    ('271121','Natural gas','Mineral fuels'),
    ('390210','Polypropylene','Chemicals'),
    ('090111','Coffee, not roasted','Agriculture'),
    ('260111','Iron ore concentrates','Mining'),
    ('870380','Electric vehicles','Automotive'),
    ('300220','Vaccines','Pharmaceuticals'),
    ('850440','Static converters','Electronics'),
]

def run():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(User).count() > 0:
            print('seed: already populated'); return
        db.add_all([
            User(email='admin@tradenexus.local', full_name='Admin User', password_hash=hash_password('Admin@12345'), role='ADMIN'),
            User(email='analyst@tradenexus.local', full_name='Analyst User', password_hash=hash_password('Analyst@12345'), role='ANALYST'),
        ])
        countries = [Country(code=c, name=n, region=r) for c,n,r in COUNTRIES]
        db.add_all(countries)
        hscodes = [HsCode(code=c, description=d, sector=s) for c,d,s in HS]
        db.add_all(hscodes)
        db.flush()
        cmap = {c.code:c for c in countries}
        hmap = {h.code:h for h in hscodes}
        batch_id = 'batch_seed_synthetic_v1'
        db.add(IngestionJob(batch_id=batch_id, source_name='Synthetic Comtrade-schema sample', source_url='local://scripts/seed.py', schema_name='comtrade_like_v1', notes='Deterministically generated sample modeled on UN Comtrade schema. NOT real UN data.', status='SUCCESS', rows_read=0, rows_inserted=0, rows_rejected=0, started_at=datetime.utcnow(), finished_at=datetime.utcnow()))
        rows = []
        reporters = ['IND','USA','CHN','DEU','JPN','GBR']
        partners = [c for c,_n,_r in COUNTRIES]
        flows = ['EXPORT','IMPORT']
        # generate 3 years * 12 months * reporters * 5 partners * 6 hs * 2 flows = 3*12*6*5*6*2 = 25920 but we'll cap to ~5000
        for year in (2022, 2023, 2024):
            for month in range(1,13):
                for reporter in reporters:
                    partner_sample = random.sample([p for p in partners if p!=reporter], 4)
                    hs_sample = random.sample(list(hmap.keys()), 5)
                    for partner in partner_sample:
                        for hs in hs_sample:
                            for flow in flows:
                                base = {
                                    ('IND','EXPORT'): 8_000_000, ('IND','IMPORT'): 9_500_000,
                                    ('USA','EXPORT'): 12_000_000, ('USA','IMPORT'): 14_000_000,
                                    ('CHN','EXPORT'): 15_000_000, ('CHN','IMPORT'): 10_000_000,
                                    ('DEU','EXPORT'): 11_000_000, ('DEU','IMPORT'): 9_000_000,
                                    ('JPN','EXPORT'): 7_000_000, ('JPN','IMPORT'): 6_500_000,
                                    ('GBR','EXPORT'): 5_000_000, ('GBR','IMPORT'): 6_000_000,
                                }[(reporter,flow)]
                                # trend + noise + sector bias
                                year_factor = 1 + (year-2022) * random.uniform(0.03, 0.12)
                                month_factor = 0.8 + (month/12)*0.4
                                noise = random.uniform(0.6, 1.6)
                                hs_bias = 1.5 if hs in ('271019','851712','854231','870323') else 1.0
                                value = Decimal(str(round(base * year_factor * month_factor * noise * hs_bias, 2)))
                                qty = Decimal(str(round(float(value) / random.uniform(2, 50), 3)))
                                rows.append(TradeRecord(year=year,month=month,reporter_id=cmap[reporter].id,partner_id=cmap[partner].id,hs_code_id=hmap[hs].id,flow=flow,trade_value_usd=value,quantity_kg=qty,source='synthetic_comtrade_v1',batch_id=batch_id))
        # dedupe in case
        seen=set(); uniq=[]
        for r in rows:
            k=(r.year,r.month,r.reporter_id,r.partner_id,r.hs_code_id,r.flow,r.batch_id)
            if k in seen: continue
            seen.add(k); uniq.append(r)
        db.add_all(uniq)
        job = db.query(IngestionJob).filter_by(batch_id=batch_id).one()
        job.rows_read = len(uniq); job.rows_inserted=len(uniq)
        db.commit()
        print(f'seed: ok rows={len(uniq)} countries={len(countries)} hs_codes={len(hscodes)}')
        print(f' years=2022-2024 reporters={reporters} flows={flows}')
    finally:
        db.close()

if __name__ == '__main__':
    run()
