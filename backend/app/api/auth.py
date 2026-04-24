"""极简 JWT auth。"""
from __future__ import annotations

from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db, settings
from app.models import User

router = APIRouter()
bearer = HTTPBearer(auto_error=True)
pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")


class RegisterRequest(BaseModel):
    username: str
    password: str
    email: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


def hash_password(p: str) -> str:
    return pwd_ctx.hash(p)


def verify_password(p: str, h: str) -> bool:
    return pwd_ctx.verify(p, h)


def make_token(uid: int) -> str:
    payload = {
        "sub": str(uid),
        "exp": datetime.utcnow() + timedelta(hours=settings.jwt_expire_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def get_current_user(
    cred: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = jwt.decode(cred.credentials, settings.jwt_secret, algorithms=["HS256"])
        uid = int(payload.get("sub") or 0)
    except (JWTError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")
    user = db.query(User).filter_by(id=uid, is_active=True).first()
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user not found")
    return user


@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter_by(username=req.username).first():
        raise HTTPException(400, "username exists")
    u = User(
        username=req.username,
        email=req.email,
        hashed_password=hash_password(req.password),
        is_superuser=(db.query(User).count() == 0),  # 第一个用户自动是 superuser
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"id": u.id, "username": u.username, "token": make_token(u.id)}


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    u = db.query(User).filter_by(username=req.username, is_active=True).first()
    if not u or not verify_password(req.password, u.hashed_password):
        raise HTTPException(401, "invalid credentials")
    return {"id": u.id, "username": u.username, "is_superuser": u.is_superuser, "token": make_token(u.id)}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "username": user.username, "is_superuser": user.is_superuser, "email": user.email}


@router.get("/notifications")
def notifications(user: User = Depends(get_current_user)):
    """简化版：暂无通知表，直接返回空列表，避免前端轮询 404。"""
    return []
