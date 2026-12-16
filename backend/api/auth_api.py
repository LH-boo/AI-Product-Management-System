"""Same-origin login with revocable, hashed session tokens."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, Integer, String
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from database import Base, SessionLocal, get_db
from models.user import User
from utils.response import ok

router = APIRouter(prefix="/api/auth", tags=["登录"])
COOKIE = "hx_session"
_attempts = {}
_lock = Lock()


class LoginSession(Base):
    __tablename__ = "login_sessions"
    digest = Column(String(64), primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    expires = Column(DateTime, nullable=False, index=True)
    password_tag = Column(String(64), nullable=False)


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=256)
    remember: bool = False


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000)
    return f"pbkdf2_sha256${salt}${key.hex()}"


def profile(user):
    return {"id": user.id, "username": user.username, "nickname": user.nickname or user.username, "role": user.role}


def account_db(request: Request, db: Session = Depends(get_db)):
    db.info["user_id"] = request.state.user["id"]
    return db


def resolve(token):
    if not token:
        return None
    with SessionLocal() as db:
        session = db.get(LoginSession, digest(token))
        if session and session.expires > datetime.utcnow():
            user = db.get(User, session.user_id)
            if user and user.status == 1 and session.password_tag == digest(user.password):
                return profile(user)
    return None


def error(status, message):
    return JSONResponse({"code": status, "message": message, "data": None}, status_code=status)


# Roles govern mutations. Business read access is shared within this installation.
WRITES = {
    "operations": {"products", "categories", "orders", "customers"},
    "warehouse": {"inventory"},
    "user": set(),
}
QUERIES = {"/api/ai/chat", "/api/ai/agent/chat", "/api/ai/intent",
           "/api/ai/rag/search", "/api/ai/rag/ask"}


def permitted(role, method, path):
    path = path.rstrip("/")
    if role == "admin":
        return True
    if path in {"/api/logs", "/api/ai/models", "/api/ai/mcp/tools"}:
        return False
    if method in {"GET", "HEAD", "OPTIONS"}:
        return True
    if method == "POST" and path in QUERIES:
        return True
    if method == "DELETE" and path.startswith("/api/products/"):
        return False
    return path.split("/")[2] in WRITES.get(role, set()) if path.startswith("/api/") else False


async def protect(request: Request, call_next):
    path = request.url.path
    public = path in ("/api/health", "/api/auth/login", "/api/auth/logout", "/pages/login.html")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return error(403, "请从本站发起请求")
    if not public and not path.startswith(("/assets/", "/css/", "/js/", "/components/")):
        try:
            request.state.user = await run_in_threadpool(resolve, request.cookies.get(COOKIE))
        except Exception:
            return error(503, "登录服务暂不可用，请检查数据库连接")
        if not request.state.user:
            if path.startswith("/api/"):
                return error(401, "请重新登录")
            return RedirectResponse("/pages/login.html", status_code=303)
        if not permitted(request.state.user["role"], request.method, path):
            return error(403, "当前角色没有此操作权限")
    if path in ("/", "/index.html"):
        return RedirectResponse("/pages/dashboard.html", status_code=303)
    response = await call_next(request)
    if not path.startswith(("/assets/", "/css/", "/js/")):
        response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    name = body.username.strip()
    ip = request.client.host if request.client else ""
    now = monotonic()
    with _lock:
        for key in list(_attempts):
            if _attempts[key][0] <= now:
                del _attempts[key]
        limit = _attempts.setdefault(ip, [now + 60, 0])
        if limit[1] >= 12:
            return error(429, "尝试过于频繁，请一分钟后重试")
        limit[1] += 1

    user = db.query(User).filter_by(username=name).first()
    stored = user.password if user else ""
    legacy = len(stored) == 64
    salt = stored.split("$")[1] if stored.startswith("pbkdf2_sha256$") else None
    encoded = password_hash(body.password, salt)
    if not user or user.status != 1 or not hmac.compare_digest(
        stored, digest(body.password) if legacy else encoded
    ):
        return error(401, "账号或密码不正确，或账号已停用")
    if legacy:
        user.password = encoded
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(days=7) if body.remember else timedelta(hours=8)
    old = digest(request.cookies.get(COOKIE, ""))
    db.query(LoginSession).filter((LoginSession.expires <= datetime.utcnow()) |
                                  (LoginSession.digest == old)).delete(synchronize_session=False)
    db.add(LoginSession(digest=digest(token), user_id=user.id, password_tag=digest(user.password),
                        expires=datetime.utcnow()+lifetime))
    db.commit()
    with _lock:
        _attempts.pop(ip, None)
    response.set_cookie(COOKIE, token, httponly=True, secure=request.url.scheme == "https",
                        samesite="lax", max_age=604800 if body.remember else None)
    return ok(profile(user))


@router.get("/me")
def me(request: Request):
    return ok(request.state.user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    db.query(LoginSession).filter_by(digest=digest(request.cookies.get(COOKIE, ""))).delete()
    db.commit()
    response.delete_cookie(COOKIE)
    return ok()
