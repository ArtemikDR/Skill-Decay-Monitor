# =============================================================================
# Модуль: src/parsers/hh_api_client.py
# Назначение: Поиск вакансий через API hh.ru с кэшированием и обработкой ошибок.
# Входные данные: Название профессии, регион и локальные настройки клиента.
# Выходные данные: Словарь с вакансиями, статусом выдачи или описанием ошибки.
# Зависимости: requests, config.py или переменные окружения.
# Версия: 0.9
# =============================================================================
"""
Модуль hh_api_client.py — клиент для отправки запросов к API hh.ru.
"""
import os
from collections import OrderedDict
from copy import deepcopy
from threading import Lock
import math #для округления
import time #отсчет паузы после запрпоса
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime #преобразует дату из HTTP-заголовка в объект Python.

import requests

try:
    import config as local_config
except ModuleNotFoundError as exc:
    if exc.name != "config":
        raise
    local_config = None
from typing import Any, Dict


class HHApiClient:
    MAX_RESULTS = 2000
    MAX_PER_PAGE = 100
    MIN_REQUEST_INTERVAL = 1.0  # Локальная пауза, не гарантия лимита со стороны hh.ru.
    CACHE_TTL = 120
    PARTIAL_CACHE_TTL = 15
    CACHE_SIZE = 8

    def __init__(self) -> None:
        self.base_url = "https://api.hh.ru"#основной адрес апи
        self.retry_at = 0.0
        self._next_request_at = 0.0
        self._search_lock = Lock()
        self._cache = OrderedDict()


        self.token = os.environ.get("HH_ACCESS_TOKEN", getattr(local_config, "HH_ACCESS_TOKEN", "")).strip()#получает токен из окружения,если нет то из файла конфига,иначе ниче пусто,
        email = os.environ.get(
            "USER_AGENT_EMAIL", getattr(local_config, "USER_AGENT_EMAIL", "")
        ).strip()#тоже самое но с почтой
        user_agent = "SkillDecayMonitor/0.9" #версия для заголовка
        if email:
            user_agent += f" ({email})" #+почта
        self.headers = {"User-Agent": user_agent, "HH-User-Agent": user_agent}
        if self.token:
            self.headers["Authorization"] = f"Bearer {self.token}" #добавляет заголовок авторизации. Слово Bearer обозначает способ передачи токена.

    def search_vacancies(self, query: str, area: str = "113") -> Dict[str, Any]:
        """Собирает выдачу поиска, не превышая доступную глубину и не теряя уже загруженные страницы."""
        query = query.strip()
        area = str(area)
        if not query:
            return {"error": "Введите профессию или навык.", "error_code": "empty_query"}
        # Используем размер страницы, позволяющий дойти до предела максимум за 20 запросов.
        per_page = self.MAX_PER_PAGE
        key = (query, area, per_page)
        if not self._search_lock.acquire(blocking=False):
            return {"error": "Уже выполняется поиск hh.ru. Дождитесь его завершения.",
                    "error_code": "busy"}
        try:
            now = time.monotonic()
            cached = self._cache.get(key)
            if cached and cached[0] > now:
                self._cache.move_to_end(key)
                data = deepcopy(cached[1])
                data["from_cache"] = True
                if data.get("partial_reason") == "rate_limit":
                    data["retry_after"] = max(0, math.ceil(self.retry_at - now))
                return data
            if cached:
                del self._cache[key]

            started = datetime.now(timezone.utc).isoformat()
            data = self._collect_pages(query, area, per_page)
            data["snapshot_time"] = started
            if "error" not in data:
                ttl = self.PARTIAL_CACHE_TTL if data["partial_reason"] else self.CACHE_TTL
                self._cache[key] = (time.monotonic() + ttl, data)
                if len(self._cache) > self.CACHE_SIZE:
                    self._cache.popitem(last=False)
            return deepcopy(data)
        finally:
            self._search_lock.release()

    def search_period(self, query: str, area: str, date_from: str, date_to: str) -> Dict[str, Any]:
        """Полный диапазон публикаций. Не заменяем его обычной выдачей или кешем."""
        if not self._search_lock.acquire(blocking=False):
            return {"error": "Поиск уже выполняется", "error_code": "busy"}
        try:
            return self._collect_pages(query, area, self.MAX_PER_PAGE, (date_from, date_to))
        finally:
            self._search_lock.release()

    def _collect_pages(self, query: str, area: str, per_page: int, period=None) -> Dict[str, Any]:
        limit_pages = self.MAX_RESULTS // per_page
        items, seen_ids = [], set()
        found, available_pages, pages_fetched = None, limit_pages, 0
        interruption = {}
        for page in range(limit_pages):
            if page >= available_pages:
                break
            result = (self._fetch_page(query, area, per_page, page, period) if period else
                      self._fetch_page(query, area, per_page, page))
            if "error" in result:
                if not items:
                    return result
                interruption = result
                break

            pages_fetched += 1
            if found is None:
                found = self._nonnegative_int(result.get("found"))
            reported_pages = self._nonnegative_int(result.get("pages"))
            if reported_pages is not None:
                available_pages = min(available_pages, reported_pages)
            elif found is not None:
                available_pages = min(available_pages, math.ceil(found / per_page))

            page_items = result["items"]
            if not page_items:
                if page > 0 or found:
                    interruption = {"error_code": "empty_page",
                                    "error": "hh.ru вернул пустую страницу раньше конца выдачи."}
                break
            for item in page_items:
                item_id = item.get("id")
                if isinstance(item_id, (int, str)) and str(item_id):
                    item_id = str(item_id)
                    if item_id in seen_ids:
                        continue
                    seen_ids.add(item_id)
                items.append(item)
                if len(items) >= self.MAX_RESULTS:
                    break
            if len(items) >= self.MAX_RESULTS:
                break
            if reported_pages is None and found is None and len(page_items) < per_page:
                break

        return {
            "items": items,
            "found": len(items) if found is None else found,
            "pages_fetched": pages_fetched,
            "result_limit": self.MAX_RESULTS,
            "truncated_by_api": (found is not None and found > self.MAX_RESULTS),
            "partial_reason": interruption.get("error_code"),
            "partial_message": interruption.get("error"),
            "retry_after": interruption.get("retry_after"),
            "from_cache": False,
        }

    @staticmethod
    def _nonnegative_int(value: Any) -> int | None:
        return value if type(value) is int and value >= 0 else None

    def _fetch_page(self, query: str, area: str, per_page: int, page: int, period=None) -> Dict[str, Any]:
        url = f"{self.base_url}/vacancies"
        params = {"text": query, "area": area, "per_page": per_page, "page": page,
                  "only_with_salary": False}
        if period:
            params.update(date_from=period[0], date_to=period[1])
        remaining = math.ceil(self.retry_at - time.monotonic())
        if remaining > 0:
            return self._rate_limit_error(remaining)
        wait = self._next_request_at - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._next_request_at = time.monotonic() + self.MIN_REQUEST_INTERVAL

        try: #ошибки сетевые сервера
            response = requests.get(url, headers=self.headers, params=params, timeout=(5, 15))#отправка гет запроса оп адресу с заголовком и параметром ,тайм аут в 5 сек и ожид в 15
        except requests.exceptions.Timeout:#прев времени
            return {"error": "hh.ru не ответил вовремя. Попробуйте позже.", "error_code": "timeout"}
        except requests.exceptions.RequestException:#ошибки бибилиотеки
            return {"error": "Не удалось подключиться к hh.ru. Проверьте соединение и повторите поиск.",
                    "error_code": "connection"}

        if response.status_code == 429: #если слишком частые запросы
            delay = self._retry_delay(response.headers.get("Retry-After")) #передает методу вычмслиения задержки
            self.retry_at = time.monotonic() + delay
            return self._rate_limit_error(delay) #возвр огр
        if response.status_code == 401:#авт не удалась
            return {"error": "hh.ru отклонил авторизацию. Проверьте токен доступа.", "error_code": "unauthorized"}
        if response.status_code == 403: #огр доступа
            return {"error": "hh.ru ограничил доступ к запросу. Проверьте настройки доступа; может потребоваться проверка на сайте hh.ru.",
                    "error_code": "forbidden"}
        if response.status_code >= 500: #всо не наши ошибки
            return {"error": "На стороне hh.ru произошёл сбой. Повторите поиск позже.", "error_code": "server"}
        if response.status_code != 200: #все ост ошибки
            return {"error": f"hh.ru отклонил запрос (код {response.status_code}). Проверьте запрос и повторите поиск.",
                    "error_code": "http_error"}

        try:
            data = response.json() #здесь получается словарь со списком вакансий.
        except ValueError:
            return {"error": "hh.ru вернул нечитаемый ответ. Повторите поиск позже.", "error_code": "invalid_response"}
        if (not isinstance(data, dict) or not isinstance(data.get("items"), list)
                or not all(isinstance(item, dict) for item in data["items"])):
            return {"error": "Ответ hh.ru не содержит ожидаемого списка вакансий.", "error_code": "invalid_response"}
        return data
#объявляет следующий метод статическим. Ему доступны переданные аргументы, а объект self ему не требуется.
    @staticmethod
    def _retry_delay(value: str | None) -> int: #метод, принимающий содержимое Retry-After и возвращающий целое число секунд.
        if value:
            try:
                seconds = float(value)#чтения ответа
                if math.isfinite(seconds) and seconds > 0:
                    return max(1, math.ceil(seconds)) #округляет и возвр мин 1 сек
            except (ValueError, TypeError):
                try:
                    retry_date = parsedate_to_datetime(value) #пытается прочитать заголовок как дату. Retry-After может задавать конкретное время следующего запроса.
                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(tzinfo=timezone.utc) #в таком случае присваивает ей пояс UTC. Здесь replace() задаёт пояс для существующего времени.
                    seconds = (retry_date - datetime.now(timezone.utc)).total_seconds()
                    if seconds > 0:
                        return max(1, math.ceil(seconds))
                except (ValueError, TypeError, OverflowError): #перехватывает ошибки чтения даты, неподходящего типа и выхода значения за допустимый диапазон.
                    pass
        return 60 #возвращает запасную паузу в 60 секунд, если подходящее значение получить не удалось

    @staticmethod
    def _rate_limit_error(seconds: int) -> Dict[str, Any]:
        return {"error": f"Слишком частые запросы к hh.ru. Повторите поиск через {seconds} сек.",
                "error_code": "rate_limit", "retry_after": seconds}
