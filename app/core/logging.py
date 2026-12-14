import json, logging, sys
from datetime import datetime, timezone
class JsonFormatter(logging.Formatter):
    def format(self, record):
        p = {'ts':datetime.now(timezone.utc).isoformat(),'level':record.levelname,'logger':record.name,'message':record.getMessage()}
        for k in ('request_id','method','path','status_code','duration_ms'):
            v = getattr(record,k,None)
            if v is not None: p[k]=v
        return json.dumps(p, ensure_ascii=True)
def configure_logging(level='INFO'):
    h = logging.StreamHandler(sys.stdout); h.setFormatter(JsonFormatter())
    root = logging.getLogger(); root.handlers=[h]; root.setLevel(level.upper())
