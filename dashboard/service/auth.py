# =============================================================================
# Модуль: dashboard/service/auth.py
# Назначение: Проверка логина и пароля владельца служебной панели.
# Входные данные: Логин и пароль, введённые в форме входа.
# Выходные данные: Результат проверки пароля по PBKDF2-хешу.
# Зависимости: hashlib, hmac.
# Версия: 0.9
# =============================================================================
import hashlib
import hmac
import os

LOGIN = os.environ.get("SDM_DEVELOPER_LOGIN", "grande_inkvisitor")
PASSWORD_SALT = os.environ.get("SDM_DEVELOPER_PASSWORD_SALT", "")
PASSWORD_HASH = os.environ.get("SDM_DEVELOPER_PASSWORD_HASH", "")


def verify_password(password: str) -> bool:
    if not PASSWORD_SALT or not PASSWORD_HASH:
        return False
    try:
        salt = bytes.fromhex(PASSWORD_SALT)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000).hex()
    return hmac.compare_digest(digest, PASSWORD_HASH)
