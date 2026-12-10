# =============================================================================
# Модуль: serve.py
# Назначение: Запуск веб-приложения через WSGI-сервер Waitress.
# Входные данные: Переменные окружения HOST и PORT.
# Выходные данные: Запущенный веб-сервер Skill Decay Monitor.
# Зависимости: waitress, dashboard.app.
# Версия: 0.9
# =============================================================================
import os

from waitress import serve

from dashboard.app import app


if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost"}:
        required = ("SDM_SESSION_SECRET", "SDM_DEVELOPER_PASSWORD_SALT", "SDM_DEVELOPER_PASSWORD_HASH")
        missing = [name for name in required if not os.getenv(name)]
        if missing:
            raise RuntimeError("Перед публичным запуском задайте секреты: " + ", ".join(missing))
        if os.getenv("SDM_HTTPS") != "1":
            raise RuntimeError("Для публичного запуска за HTTPS задайте SDM_HTTPS=1.")
    serve(app, host=host, port=int(os.getenv("PORT", "8000")))
