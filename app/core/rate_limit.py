import time, threading
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
class _Bucket:
    def __init__(self, rate):
        self.rate=float(rate); self.capacity=float(rate); self.tokens=float(rate); self.updated=time.monotonic(); self.lock=threading.Lock()
    def allow(self):
        with self.lock:
            now=time.monotonic(); self.tokens=min(self.capacity, self.tokens + (now-self.updated)*(self.rate/60.0)); self.updated=now
            if self.tokens>=1.0: self.tokens-=1.0; return True
            return False
class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, rate_per_minute=120): super().__init__(app); self.rate=rate_per_minute; self.buckets={}; self.lock=threading.Lock()
    def _b(self, key):
        with self.lock:
            if key not in self.buckets: self.buckets[key]=_Bucket(self.rate)
            return self.buckets[key]
    async def dispatch(self, request: Request, call_next):
        if request.url.path in ('/healthz','/healthz/ready'): return await call_next(request)
        ip = request.client.host if request.client else 'unknown'
        if not self._b(ip).allow():
            rid = getattr(request.state,'request_id',None)
            return JSONResponse(status_code=429, content={'error':{'code':'rate_limited','message':'Too many requests','details':None},'request_id':rid})
        return await call_next(request)
