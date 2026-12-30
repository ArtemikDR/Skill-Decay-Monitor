# =============================================================================
# Модуль: dashboard/services/report_mail.py
# Назначение: Подтверждение почты и доставка еженедельных отчётов Вехи.
# Входные данные: Адрес владельца профиля, текст письма и переменные SMTP.
# Выходные данные: Письмо по защищённому соединению или ошибка доставки.
# Зависимости: Стандартная библиотека Python.
# Версия: 1.0
# =============================================================================
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid


def address(raw: object) -> str:
    if not isinstance(raw, str) or len(raw) > 254 or not raw.isascii():
        return ""
    local, _, domain = raw.strip(" ").rpartition("@")
    if not re.fullmatch(r"[a-zA-Z0-9.!#$%&'*+/=?^_{}|~-]{1,64}", local):
        return ""
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return ""
    if "." not in domain or any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                                for label in domain.split(".")):
        return ""
    return local + "@" + domain.lower()


def enabled() -> bool:
    port = os.getenv("VEKHA_SMTP_PORT", "465")
    return (os.getenv("VEKHA_MAIL_ENABLED") == "1"
            and bool(address(os.getenv("VEKHA_MAIL_FROM")))
            and all(os.getenv("VEKHA_SMTP_" + k) for k in ("HOST", "USER", "PASSWORD"))
            and port in ("465", "587"))


def send(to: str, subject: str, body: str) -> None:
    if not enabled() or not address(to):
        raise ValueError("Почта не настроена.")
    message = EmailMessage()
    message["From"] = "Излом <" + address(os.environ["VEKHA_MAIL_FROM"]) + ">"
    message["To"] = address(to)
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=os.environ["VEKHA_MAIL_FROM"].split("@")[-1])
    message.set_content(body, charset="utf-8")
    host = os.environ["VEKHA_SMTP_HOST"]
    port = int(os.getenv("VEKHA_SMTP_PORT", "465"))
    context = ssl.create_default_context()
    smtp = (smtplib.SMTP_SSL(host, port, context=context, timeout=15) if port == 465
            else smtplib.SMTP(host, port, timeout=15))
    try:
        if port == 587:
            smtp.starttls(context=context)
        smtp.login(os.environ["VEKHA_SMTP_USER"], os.environ["VEKHA_SMTP_PASSWORD"])
        smtp.send_message(message)
    finally:
        smtp.close()
