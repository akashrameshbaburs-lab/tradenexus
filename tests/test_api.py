from datetime import date

def sample_records():
    # synthetic comtrade-schema-like rows (NOT real UN data)
    return [
        {"year":2023,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"EXPORT","trade_value_usd":"1000000.00","quantity_kg":"5000.000"},
        {"year":2023,"month":2,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"EXPORT","trade_value_usd":"1200000.00","quantity_kg":"6000.000"},
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"EXPORT","trade_value_usd":"1800000.00","quantity_kg":"8000.000"},
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"CHN","hs_code":"851712","flow":"EXPORT","trade_value_usd":"500000.00","quantity_kg":"2000.000"},
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"300490","flow":"EXPORT","trade_value_usd":"700000.00","quantity_kg":"1000.000"},
        {"year":2023,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"300490","flow":"EXPORT","trade_value_usd":"600000.00","quantity_kg":"900.000"},
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"IMPORT","trade_value_usd":"300000.00","quantity_kg":"1000.000"},
    ]

def ingest(client, admin_headers, records=None):
    payload = {"source_name":"Synthetic Comtrade-schema sample","source_url":"local://test","notes":"synthetic test data (not real UN Comtrade)","records": records or sample_records()}
    r = client.post('/api/v1/ingest', json=payload, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()

def test_health(client):
    r = client.get('/healthz'); assert r.status_code==200 and r.json()['status']=='ok'

def test_ready(client):
    r = client.get('/healthz/ready'); assert r.status_code==200 and r.json()['db']=='ok'

def test_auth_me(client, admin_headers):
    r = client.get('/api/v1/auth/me', headers=admin_headers); assert r.status_code==200; assert r.json()['role']=='ADMIN'

def test_login_invalid(client):
    r = client.post('/api/v1/auth/login', json={'email':'nobody@example.com','password':'x'})
    assert r.status_code==401; assert r.json()['error']['code']=='invalid_credentials'

def test_rbac_analyst_cannot_ingest(client, analyst_headers):
    r = client.post('/api/v1/ingest', json={"source_name":"x","source_url":"","notes":"","records":sample_records()[:1]}, headers=analyst_headers)
    assert r.status_code==403

def test_ingest_and_jobs(client, admin_headers):
    res = ingest(client, admin_headers)
    assert res['status']=='SUCCESS'
    assert res['rows_inserted']==7
    assert res['rows_rejected']==0
    jobs = client.get('/api/v1/ingest/jobs', headers=admin_headers).json()
    assert jobs['meta']['total']==1
    job = client.get(f"/api/v1/ingest/jobs/{res['batch_id']}", headers=admin_headers)
    assert job.status_code==200
    assert job.json()['rows_inserted']==7

def test_ingest_rejects_bad_rows(client, admin_headers):
    # business-rule rejection: same reporter/partner
    bad = [
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"EXPORT","trade_value_usd":"100.00","quantity_kg":"1.000"},
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"IND","hs_code":"851712","flow":"EXPORT","trade_value_usd":"1","quantity_kg":"1"},
    ]
    res = ingest(client, admin_headers, bad)
    assert res['rows_inserted']==1
    assert res['rows_rejected']==1
    assert len(res['errors'])==1

def test_ingest_schema_rejects_invalid_flow(client, admin_headers):
    bad = {"source_name":"x","source_url":"","notes":"","records":[
        {"year":2024,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"SIDEWAYS","trade_value_usd":"1","quantity_kg":"1"}
    ]}
    r = client.post('/api/v1/ingest', json=bad, headers=admin_headers)
    assert r.status_code == 422

def test_list_countries_and_hs(client, admin_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/countries', headers=admin_headers)
    assert r.status_code==200
    codes = {c['code'] for c in r.json()}
    assert {'IND','USA','CHN'}.issubset(codes)
    r = client.get('/api/v1/hs-codes?q=851712', headers=admin_headers)
    assert r.status_code==200
    assert r.json()['meta']['total'] >= 1

def test_trade_records_filter(client, admin_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/trade-records?year=2024&flow=EXPORT&reporter=IND', headers=admin_headers)
    assert r.status_code==200
    items = r.json()['items']
    assert len(items) == 3
    assert all(i['year']==2024 and i['flow']=='EXPORT' for i in items)

def test_top_partners(client, admin_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/analytics/top-partners?year=2024&reporter=IND&flow=EXPORT&limit=5', headers=admin_headers)
    assert r.status_code==200
    data = r.json()
    assert data[0]['partner_code']=='USA'
    assert data[0]['total_value_usd'] == 2500000.0

def test_yoy_growth(client, admin_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/analytics/yoy?reporter=IND&hs=851712&flow=EXPORT', headers=admin_headers)
    assert r.status_code==200
    data = r.json()
    assert data[0]['year']==2023 and data[0]['yoy_growth_pct'] is None
    assert data[1]['year']==2024
    # 2023 total = 2,200,000; 2024 total = 2,300,000 => 4.55%
    assert data[1]['yoy_growth_pct'] == 4.55

def test_hs_share(client, admin_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/analytics/hs-share?year=2024&reporter=IND&flow=EXPORT&limit=10', headers=admin_headers)
    assert r.status_code==200
    data = r.json()
    total_share = sum(x['share_pct'] for x in data)
    assert abs(total_share - 100.0) < 0.01
    assert data[0]['hs_code']=='851712'

def test_anomalies(client, admin_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/analytics/anomalies?year=2024&reporter=IND&flow=EXPORT&threshold_pct=30', headers=admin_headers)
    assert r.status_code==200
    data = r.json()
    # CHN/851712 appears in 2024 but not 2023 => NEW_OR_SPIKE
    flags = {(d['partner_code'], d['hs_code']): d['flag'] for d in data}
    assert flags.get(('CHN','851712')) == 'NEW_OR_SPIKE'

def test_analyst_can_read_analytics(client, admin_headers, analyst_headers):
    ingest(client, admin_headers)
    r = client.get('/api/v1/analytics/top-partners?year=2024&reporter=IND&flow=EXPORT', headers=analyst_headers)
    assert r.status_code==200

def test_unauthorized(client):
    r = client.get('/api/v1/countries')
    assert r.status_code==401

def test_validation_error_envelope(client, admin_headers):
    bad = {"source_name":"x","source_url":"","notes":"","records":[{"year":2024,"month":1,"reporter_code":"IND","partner_code":"USA","hs_code":"851712","flow":"EXPORT"}]} # missing fields
    r = client.post('/api/v1/ingest', json=bad, headers=admin_headers)
    assert r.status_code==422
    assert r.json()['error']['code']=='validation_error'
