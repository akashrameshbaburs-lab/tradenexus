import base64, hashlib, hmac, os, secrets
from datetime import datetime, timedelta, timezone
import jwt
from app.core.config import settings
ALGO = 'HS256'
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=64)
    return 'scrypt$16384$8$1$%s$%s' % (base64.b64encode(salt).decode(), base64.b64encode(dk).decode())
def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split('$')
        if scheme != 'scrypt': return False
        dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p), dklen=len(base64.b64decode(dk_b64)))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False
def create_access_token(subject: str, role: str, expires_minutes: int | None = None) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes or settings.access_token_minutes)
    return jwt.encode({'sub':subject,'role':role,'exp':exp,'iat':datetime.now(timezone.utc),'jti':secrets.token_hex(8)}, settings.secret_key, algorithm=ALGO)
def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGO])
