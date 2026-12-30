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
from dashboard.services.weekly_reports import start_scheduler


if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    from dashboard.public import assets_ready, validate_hosted
    validate_hosted(app, host)
    if not assets_ready():
        raise RuntimeError("Отсутствует актуальный прогноз, словарь или файл интерфейса.")
    if app.config["SDM_PUBLIC"]:
        app.logger.setLevel("INFO")
        if app.config.get("SDM_PUBLIC_ACCOUNTS"):
            start_scheduler(require_consent=True)
    else:
        start_scheduler()
    proxy = os.getenv("SDM_TRUSTED_PROXY", "").strip()
    if proxy == "*":
        raise RuntimeError("Укажите конкретный адрес доверенного прокси.")
    options = dict(trusted_proxy=proxy, trusted_proxy_count=1,
                   trusted_proxy_headers={"x-forwarded-for","x-forwarded-proto"}) if proxy else {}
    serve(app, host=host, port=int(os.getenv("PORT","8000")), threads=8, connection_limit=128,
          channel_timeout=75, max_request_header_size=16384, max_request_body_size=65536, **options)
