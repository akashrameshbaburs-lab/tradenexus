"""Micro-benchmark for TradeNexus analytics endpoints (local SQLite, seeded)."""
import os, sys, time, statistics, json
os.environ.setdefault('DATABASE_URL','sqlite:///./bench.db')
os.environ.setdefault('SECRET_KEY','bench-secret-key-1234567890-32bytes!!')
os.environ.setdefault('APP_ENV','test')
os.environ.setdefault('RATE_LIMIT_PER_MINUTE','100000')
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
from app.main import app
from app.db.base import Base
from app.db.session import engine

# seed via script logic
from scripts.seed import run as seed_run

def run(n=100):
    if os.path.exists('bench.db'): os.remove('bench.db')
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed_run()
    c = TestClient(app)
    token = c.post('/api/v1/auth/login', json={'email':'admin@tradenexus.example.com','password':'Admin@12345'}).json()['access_token']
    h = {'Authorization': f'Bearer {token}'}

    def timeit(fn, count):
        samples=[]
        for _ in range(count):
            t=time.perf_counter(); r=fn(); samples.append((time.perf_counter()-t)*1000)
            assert r.status_code==200
        return {'count':count,'avg_ms':round(statistics.mean(samples),2),'p95_ms':round(statistics.quantiles(samples,n=20)[18],2),'max_ms':round(max(samples),2)}

    results = {
        'healthz': timeit(lambda: c.get('/healthz'), 200),
        'top_partners': timeit(lambda: c.get('/api/v1/analytics/top-partners?year=2024&reporter=IND&flow=EXPORT&limit=10', headers=h), n),
        'yoy': timeit(lambda: c.get('/api/v1/analytics/yoy?reporter=IND&hs=851712&flow=EXPORT', headers=h), n),
        'hs_share': timeit(lambda: c.get('/api/v1/analytics/hs-share?year=2024&reporter=IND&flow=EXPORT&limit=10', headers=h), n),
        'anomalies': timeit(lambda: c.get('/api/v1/analytics/anomalies?year=2024&reporter=IND&flow=EXPORT&threshold_pct=30', headers=h), n),
    }
    print(json.dumps(results, indent=2))

if __name__ == '__main__':
    run()
