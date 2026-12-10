# =============================================================================
# Модуль: config.example.py
# Назначение: Шаблон локальных настроек подключения к API hh.ru.
# Входные данные: Локальные значения токена и адреса электронной почты.
# Выходные данные: Пример конфигурации для копирования в config.py.
# Зависимости: Используется src.parsers.hh_api_client.
# Версия: 0.9
# =============================================================================
# Copy to config.py for local use. Never commit real credentials.
# Environment variables HH_ACCESS_TOKEN and USER_AGENT_EMAIL take precedence.
HH_CLIENT_ID: str = ""
HH_CLIENT_SECRET: str = ""
HH_ACCESS_TOKEN: str = ""
USER_AGENT_EMAIL: str = ""
