from typing import Callable, List

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.models import User, UserSession

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    cookie_token = request.cookies.get("nexusops_session")
    auth_token = token or cookie_token
    if cookie_token and not token and request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin", "").rstrip("/")
        allowed_origins = {item.rstrip("/") for item in get_settings().cors_origins_list}
        if not origin or origin not in allowed_origins:
            raise HTTPException(status_code=403, detail="Cross-origin request rejected")
    payload = decode_access_token(auth_token) if auth_token else None
    if payload is None:
        raise credentials_exception
    username: str | None = payload.get("sub")
    if username is None:
        raise credentials_exception
    jti: str | None = payload.get("jti")
    if jti:
        sess = db.query(UserSession).filter(UserSession.jti == jti).first()
        if sess is None or sess.is_revoked:
            raise credentials_exception
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def require_roles(allowed_roles: List[str]) -> Callable:
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}",
            )
        return current_user

    return role_checker


require_admin = require_roles(["administrator"])
require_operator = require_roles(["administrator", "operator"])
require_viewer = require_roles(["administrator", "operator", "viewer"])
