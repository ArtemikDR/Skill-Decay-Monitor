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
PASSWORD_SALT = bytes.fromhex(os.environ.get("SDM_DEVELOPER_PASSWORD_SALT", "0974067e9c9048773a9a76cb8924d414"))
PASSWORD_HASH = os.environ.get("SDM_DEVELOPER_PASSWORD_HASH", "2a3d43d5ca61508f304a3f281813803781ec217fdf2ee88db9b55e1286c17c9e")


def verify_password(password: str) -> bool:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), PASSWORD_SALT, 310_000).hex()
    return hmac.compare_digest(digest, PASSWORD_HASH)
