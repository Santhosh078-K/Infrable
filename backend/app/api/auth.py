import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, oauth2_scheme
from app.core.security import (
    create_access_token,
    decode_access_token,
    get_password_hash,
    verify_password,
)
from app.models.models import AuditLog, LoginAttempt, User, UserSession
from app.schemas.schemas import UserOut

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

MAX_LOGIN_ATTEMPTS = 5
MAX_IP_LOGIN_ATTEMPTS = 25
LOCKOUT_SECONDS = 300


def _check_rate_limit(db: Session, key: str, ip_key: str) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=LOCKOUT_SECONDS)
    # Bounded cleanup of expired attempts
    db.query(LoginAttempt).filter(LoginAttempt.attempted_at < cutoff).delete()
    db.commit()
    recent_count = (
        db.query(LoginAttempt)
        .filter(LoginAttempt.rate_key == key, LoginAttempt.attempted_at >= cutoff)
        .count()
    )
    ip_count = (
        db.query(LoginAttempt)
        .filter(LoginAttempt.rate_key == ip_key, LoginAttempt.attempted_at >= cutoff)
        .count()
    )
    if recent_count >= MAX_LOGIN_ATTEMPTS or ip_count >= MAX_IP_LOGIN_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
        )


def _record_failure(db: Session, key: str, ip_key: str) -> None:
    db.add(LoginAttempt(rate_key=key))
    db.add(LoginAttempt(rate_key=ip_key))
    db.commit()


def _clear_failures(db: Session, key: str) -> None:
    db.query(LoginAttempt).filter(LoginAttempt.rate_key == key).delete()
    db.commit()


@router.post("/login")
def login(
    request: Request,
    response: Response,
    remember_me: bool = Form(default=True),
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{form_data.username}:{client_ip}"
    ip_key = f"__ip__:{client_ip}"
    _check_rate_limit(db, rate_key, ip_key)

    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        _record_failure(db, rate_key, ip_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    _clear_failures(db, rate_key)
    settings = get_settings()
    jti = uuid.uuid4().hex
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    token = create_access_token(
        subject=user.username,
        role=user.role,
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        jti=jti,
    )
    db.add(
        UserSession(
            user_id=user.id,
            jti=jti,
            is_revoked=False,
            expires_at=expires_at,
        )
    )
    db.add(
        AuditLog(
            user_id=user.id,
            action="USER_LOGIN",
            target=user.username,
            details="User authenticated successfully",
        )
    )
    db.commit()
    response.set_cookie(
        key="nexusops_session",
        value=token,
        httponly=True,
        secure=settings.APP_ENV.lower() == "production",
        samesite="strict",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60 if remember_me else None,
        path="/",
    )
    return {"status": "authenticated"}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    token: str | None = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payload = decode_access_token(token or request.cookies.get("nexusops_session", "")) or {}
    jti = payload.get("jti")
    if jti:
        sess = (
            db.query(UserSession)
            .filter(UserSession.jti == jti, UserSession.user_id == current_user.id)
            .first()
        )
        if sess:
            sess.is_revoked = True
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_LOGOUT",
            target=current_user.username,
            details="User session revoked on logout",
        )
    )
    db.commit()
    response.delete_cookie(
        key="nexusops_session",
        httponly=True,
        secure=get_settings().APP_ENV.lower() == "production",
        samesite="strict",
        path="/",
    )
    return {"status": "logged_out"}


@router.get("/me", response_model=UserOut)
def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("/setup-status")
def setup_status(db: Session = Depends(get_db)):
    return {"initialized": db.query(User).count() > 0}


class SetupAdminRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=12, max_length=128)


@router.post("/setup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def first_run_setup(payload: SetupAdminRequest, db: Session = Depends(get_db)):
    if db.query(User).count() > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup already completed.",
        )
    admin = User(
        username=payload.username.strip(),
        email=payload.email.strip(),
        password_hash=get_password_hash(payload.password),
        role="administrator",
        is_active=True,
    )
    db.add(admin)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Setup already completed or user exists.",
        )
    db.add(AuditLog(user_id=admin.id, action="ADMIN_SETUP", target=admin.username, details="One-time administrator setup completed"))
    db.commit()
    db.refresh(admin)
    return admin
