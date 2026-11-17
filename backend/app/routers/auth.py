from fastapi import APIRouter, Depends, HTTPException, status
from datetime import timedelta
import hashlib
import os

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import User, utc_now
from app.schemas import LoginRequest, RegisterRequest, RegistrationResponse, TokenResponse, UserRead
from app.email_service import create_verification_token, send_verification_email
from app.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def normalize_email(email: str) -> str:
    return email.strip().lower()


def session_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user),
        user=UserRead.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, session: Session = Depends(get_session)):
    identifier = payload.username.strip().lower()
    user = session.scalar(
        select(User).where(or_(User.username == identifier, User.email == identifier))
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu cuenta está desactivada. Contacta con un administrador.",
        )
    if user.verification_token_hash is not None and user.email_verified_at is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Confirma tu correo antes de iniciar sesión.")
    user.last_login_at = utc_now()
    session.commit()
    session.refresh(user)
    return session_response(user)


@router.post("/register", response_model=RegistrationResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, session: Session = Depends(get_session)):
    username = payload.username.strip().lower()
    email = normalize_email(payload.email)
    if session.scalar(select(User).where(User.username == username)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ese nombre de usuario ya existe")
    if session.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ese correo ya está registrado")

    user = User(
        username=username,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="user",
        is_active=True,
    )
    token, token_hash = create_verification_token()
    user.verification_token_hash = token_hash
    user.verification_expires_at = utc_now() + timedelta(hours=24)
    session.add(user)
    session.commit()
    session.refresh(user)
    try:
        send_verification_email(user, token)
    except Exception as error:
        session.delete(user)
        session.commit()
        raise HTTPException(status_code=503, detail=f"No se pudo enviar el correo de verificación: {error}") from error
    return RegistrationResponse(message="Revisa tu correo para confirmar la cuenta.", user=UserRead.model_validate(user))


@router.get("/verify-email", response_model=TokenResponse)
def verify_email(token: str, session: Session = Depends(get_session)):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    user = session.scalar(select(User).where(User.verification_token_hash == token_hash))
    if user is None or user.verification_expires_at is None or user.verification_expires_at < utc_now():
        raise HTTPException(status_code=400, detail="El enlace de verificación no es válido o ha caducado.")
    user.email_verified_at = utc_now()
    user.verification_token_hash = None
    user.verification_expires_at = None
    session.commit()
    session.refresh(user)
    return session_response(user)


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)):
    return UserRead.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(_user: User = Depends(get_current_user)):
    # Las sesiones son tokens firmados sin estado; el cliente descarta el token.
    return None
