"""登入驗證 (後端把關)。

密碼只放環境變數:AUTH_ADMIN_PASSWORD (管理者 admin)、AUTH_GA_PASSWORD (總務處 ga),各至少 12 字。
沒設定或太短 → 該帳號不能登入 (預設拒絕,不會退回任何內建密碼)。

登入成功發一張簽章憑證 (帳號.到期時間.簽章),前端每次請求以 Authorization: Bearer 帶上,後端不存狀態。
簽章金鑰由該帳號密碼以 scrypt 推導 → 改密碼後舊憑證立即失效,服務重啟則不影響已登入者。

require_user 掛在整個 app:除 PUBLIC 列出者外一律要登入,新增的 API 預設就有保護。
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from functools import lru_cache
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

ACCOUNTS = {"admin": ("管理者", "AUTH_ADMIN_PASSWORD"), "ga": ("總務處", "AUTH_GA_PASSWORD")}
MIN_LEN = 12
TTL_S = 30 * 24 * 3600
# 不需登入的 (方法, 路徑):健康檢查、登入、造訪計數 (只回彙總數字)
PUBLIC = {("GET", "/api/health"), ("POST", "/api/login"), ("POST", "/api/visit")}

MAX_FAILS, WINDOW_S = 20, 300
_fails: dict[str, list[float]] = {}


def _password(user: str) -> Optional[str]:
    p = os.getenv(ACCOUNTS[user][1], "") if user in ACCOUNTS else ""
    return p if len(p) >= MIN_LEN else None


@lru_cache(maxsize=8)
def _key(user: str, password: str) -> bytes:
    return hashlib.scrypt(password.encode(), salt=f"campus-twin:{user}".encode(), n=2 ** 14, r=8, p=1)


def _sign(user: str, exp: str, password: str) -> str:
    return hmac.new(_key(user, password), f"{user}.{exp}".encode(), hashlib.sha256).hexdigest()


def issue(user: str, password: str) -> str:
    exp = str(int(time.time()) + TTL_S)
    return f"{user}.{exp}.{_sign(user, exp, password)}"


def verify(token: str) -> Optional[str]:
    """憑證有效回帳號,否則 None。"""
    parts = token.split(".")
    if len(parts) != 3 or not token.isascii() or not parts[1].isdigit():
        return None
    user, exp, sig = parts
    password = _password(user)
    if password is None or not hmac.compare_digest(sig, _sign(user, exp, password)):
        return None
    return user if int(exp) > time.time() else None


def require_user(request: Request) -> Optional[str]:
    if (request.method, request.url.path.rstrip("/")) in PUBLIC:
        return None
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    user = verify(token) if scheme.lower() == "bearer" else None
    if user is None:
        raise HTTPException(401, "請先登入", headers={"WWW-Authenticate": "Bearer"})
    return user


def require_admin(user: Optional[str] = Depends(require_user)) -> None:
    """訪客 IP、回饋明細等個資。"""
    if user != "admin":
        raise HTTPException(403, "僅管理者可查看")


class LoginIn(BaseModel):
    user: str = Field(max_length=40)
    password: str = Field(max_length=200)


class LoginOut(BaseModel):
    token: str
    user: str
    role: str
    is_admin: bool


router = APIRouter(prefix="/api", tags=["auth"])


def _client(request: Request) -> str:
    # 取最後一跳 (由我方代理附加);第一個可由使用者自行偽造,不能用來限制次數
    xff = request.headers.get("x-forwarded-for", "")
    return xff.split(",")[-1].strip() or (request.client.host if request.client else "")


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request) -> LoginOut:
    if not any(_password(u) for u in ACCOUNTS):
        raise HTTPException(503, "伺服器尚未設定登入密碼,請聯絡管理者")
    now, who = time.time(), _client(request)
    for k in [k for k, v in _fails.items() if now - v[-1] > WINDOW_S]:
        _fails.pop(k, None)
    recent = [t for t in _fails.get(who, []) if now - t <= WINDOW_S]
    if len(recent) >= MAX_FAILS:
        raise HTTPException(429, "登入失敗次數過多,請 5 分鐘後再試")
    user = body.user.strip().lower()
    password = _password(user)
    if password is None or not hmac.compare_digest(body.password.encode(), password.encode()):
        _fails[who] = recent + [now]
        raise HTTPException(401, "帳號或密碼錯誤")
    return LoginOut(token=issue(user, password), user=user, role=ACCOUNTS[user][0], is_admin=user == "admin")
