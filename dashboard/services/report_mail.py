"""Локальная тестовая почта. Реальные письма по умолчанию не отправляются."""
import os
import tempfile
from email.message import EmailMessage
from pathlib import Path
from uuid import uuid4

from dashboard.services.accounts import profile_dir


def mode():
    return "test" if os.getenv("VEKHA_MAIL_TEST") == "1" else "disabled"


def deliver(recipient, subject, body, message_key=None):
    if mode() != "test":
        raise RuntimeError("Отправка писем ещё не подключена.")
    folder = profile_dir() / "test-outbox"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = message_key or uuid4().hex
    # Идентификаторы задаются только сервером. Повторный запуск отчёта
    # сохраняет один и тот же файл, не создавая второе письмо.
    if not name.replace("-", "").isalnum():
        raise ValueError("Invalid message key")
    message = EmailMessage()
    message["From"] = "vekha-test@example.invalid"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    handle, path = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(message.as_bytes())
        os.replace(path, folder / (name + ".eml"))
    finally:
        if os.path.exists(path):
            os.unlink(path)
