# =============================================================================
# Модуль: scripts/generate_service_credentials.py
# Назначение: Создание секретов служебного входа для публичного хостинга.
# Входные данные: Логин и пароль, вводимый без отображения в терминале.
# Выходные данные: Значения переменных окружения с солью и PBKDF2-хешем.
# Зависимости: Стандартные библиотеки Python.
# Версия: 0.9
# =============================================================================
import getpass
import hashlib
import secrets


def main() -> None:
    login = input("Логин разработчика [grande_inkvisitor]: ").strip() or "grande_inkvisitor"
    password = getpass.getpass("Новый пароль (не менее 20 символов): ")
    confirmation = getpass.getpass("Повторите пароль: ")
    if len(password) < 20 or password != confirmation:
        raise SystemExit("Пароль должен содержать не менее 20 символов, вводы должны совпадать.")

    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000).hex()
    print("\nДобавьте эти переменные в защищённые настройки хостинга:")
    print(f"SDM_DEVELOPER_LOGIN={login}")
    print(f"SDM_DEVELOPER_PASSWORD_SALT={salt.hex()}")
    print(f"SDM_DEVELOPER_PASSWORD_HASH={password_hash}")
    print(f"SDM_SESSION_SECRET={secrets.token_hex(32)}")
    print("SDM_HTTPS=1")


if __name__ == "__main__":
    main()
