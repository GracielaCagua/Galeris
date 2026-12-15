import hashlib
import os
import secrets
import smtplib
from email.message import EmailMessage
from urllib.parse import quote

from app.models import User


def create_verification_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()


def send_verification_email(user: User, token: str) -> None:
    host = os.getenv("GALLERIS_SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("GALLERIS_SMTP_PORT", "587"))
    username = os.getenv("GALLERIS_SMTP_USER", "Galeris@gmail.com")
    password = os.getenv("GALLERIS_SMTP_PASSWORD", "")
    sender = os.getenv("GALLERIS_MAIL_FROM", username)
    public_url = os.getenv("GALLERIS_PUBLIC_URL", "http://localhost:5173").rstrip("/")
    if not password:
        raise RuntimeError("Falta GALLERIS_SMTP_PASSWORD en el archivo .env")

    link = f"{public_url}/verificar-email?token={quote(token)}"
    message = EmailMessage()
    message["Subject"] = "Confirma tu correo de Galeris"
    message["From"] = sender
    message["To"] = user.email
    message.set_content(
        f"Hola {user.full_name or user.username},\n\n"
        f"Confirma tu cuenta de Galeris con este enlace:\n{link}\n\n"
        "El enlace caduca en 24 horas."
    )
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.send_message(message)
