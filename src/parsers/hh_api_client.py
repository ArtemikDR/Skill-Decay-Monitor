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
from typing import Any, Dict, NamedTuple


class _SearchEntry(NamedTuple):
    expires: float
    started: float
    data: Dict[str, Any]


class HHApiClient:
    MAX_RESULTS = 2000
    MAX_PER_PAGE = 100
    MIN_REQUEST_INTERVAL = 1.0  # Локальная пауза, не гарантия лимита со стороны hh.ru.
    CACHE_TTL = 120
    PARTIAL_CACHE_TTL = 15
    CACHE_SIZE = 8
    SEARCH_BUDGET = 25.0  # Время для начала запросов, ожидание отдельного ответа тоже ограничено.
    RESUMABLE = {"timeout", "connection", "server", "rate_limit", "budget"}

    def __init__(self, *, publication_window: tuple[str, str] | None = None) -> None:
        self.publication_window = publication_window
        self.base_url = "https://api.hh.ru"#основной адрес апи
        self.retry_at = 0.0
        self._next_request_at = 0.0
        self._search_lock = Lock()
        self._cache_lock = Lock()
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
        # Уже готовые данные доступны и во время другого сетевого запроса.
        with self._cache_lock:
            now = time.monotonic()
            # Неполные ответы можно продолжить до конца общего срока хранения.
            for old_key in list(self._cache):
                if self._cache[old_key].started + self.CACHE_TTL <= now:
                    del self._cache[old_key]
            cached = self._cache.get(key)
            if cached and cached.expires > now:
                self._cache.move_to_end(key)
                return self._result(cached.data, cached.expires, from_cache=True)
            if not self._search_lock.acquire(blocking=False):
                return {"error": "Уже выполняется поиск hh.ru. Дождитесь его завершения.",
                        "error_code": "busy"}
        try:
            # При повторном запросе продолжаем с первой неполученной страницы.
            # Срок хранения отсчитываем от первой попытки, даже если сеть снова недоступна.
            started, previous = now, None
            if (cached and now < cached.started + self.CACHE_TTL
                    and cached.data["partial_reason"] in self.RESUMABLE):
                started, previous = cached.started, cached.data
            data = self._collect_pages(query, area, per_page, previous)
            if "error" not in data:
                ttl = self.PARTIAL_CACHE_TTL if data["partial_reason"] else self.CACHE_TTL
                if data["partial_reason"] == "rate_limit":
                    ttl = data["retry_after"]
                elif data["partial_reason"] == "budget":
                    ttl = self.MIN_REQUEST_INTERVAL
                expires = min(started + self.CACHE_TTL, time.monotonic() + ttl)
                with self._cache_lock:
                    self._cache[key] = _SearchEntry(expires, started, data)
                    self._cache.move_to_end(key)
                    if len(self._cache) > self.CACHE_SIZE:
                        self._cache.popitem(last=False)
                return self._result(data, expires, from_cache=False)
            return data
        finally:
            self._search_lock.release()

    def _result(self, stored: Dict[str, Any], expires: float, from_cache: bool) -> Dict[str, Any]:
        data = deepcopy(stored)
        data["from_cache"] = from_cache
        reason = data["partial_reason"]
        if reason in self.RESUMABLE:
            delay = max(1, math.ceil(max(expires, self.retry_at) - time.monotonic()))
            data["retry_after"] = delay
            if reason == "rate_limit":
                data["partial_message"] = self._rate_limit_error(delay)["error"]
            else:
                message = data["partial_message"].partition(". ")[0].rstrip(".")
                data["partial_message"] = f"{message}. Повторите поиск через {delay} сек."
        return data

    def _collect_pages(self, query: str, area: str, per_page: int,
                       previous: Dict[str, Any] | None = None) -> Dict[str, Any]:
        limit_pages = self.MAX_RESULTS // per_page
        deadline = time.monotonic() + self.SEARCH_BUDGET
        sample_started_at = datetime.now(timezone.utc).isoformat()
        items, seen_ids = [], set()
        found, available_pages, pages_fetched = None, limit_pages, 0
        if previous:
            items = list(previous["items"])
            seen_ids = {str(item["id"]) for item in items if item.get("id") is not None}
            found = previous["reported_found"]
            available_pages = previous["available_pages"]
            pages_fetched = previous["pages_fetched"]
            sample_started_at = previous["sample_started_at"]
        reused_pages = pages_fetched
        interruption = {}
        for page in range(pages_fetched, limit_pages):
            if page >= available_pages:
                break
            result = self._fetch_page(query, area, per_page, page, deadline)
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
                    if not items:
                        return interruption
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

        # Дубли и изменение числа страниц могут уменьшить выборку без сетевой ошибки.
        if not interruption and found is None and items:
            interruption = {"error_code": "unknown_total",
                            "error": "hh.ru не указал общее количество вакансий."}
        if not interruption and found is not None and len(items) != min(found, self.MAX_RESULTS):
            interruption = {"error_code": "incomplete",
                            "error": "Количество уникальных вакансий отличается от заявленного hh.ru."}
        return {
            "items": items,
            "reported_found": found,
            "available_pages": available_pages,
            "sample_started_at": sample_started_at,
            "reused_pages": reused_pages,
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

    def _fetch_page(self, query: str, area: str, per_page: int, page: int,
                    deadline: float) -> Dict[str, Any]:
        url = f"{self.base_url}/vacancies"
        params = {"text": query, "area": area, "per_page": per_page, "page": page,
                  "only_with_salary": False}
        if self.publication_window:
            params["date_from"], params["date_to"] = self.publication_window
        remaining = math.ceil(self.retry_at - time.monotonic())
        if remaining > 0:
            return self._rate_limit_error(remaining)
        if max(self._next_request_at, time.monotonic()) >= deadline:
            return {"error": "Время загрузки страниц истекло.", "error_code": "budget"}
        wait = self._next_request_at - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        now = time.monotonic()
        remaining = max(.1, deadline - now)
        connect = min(5, remaining / 2)
        timeout = (connect, min(15, remaining - connect))
        self._next_request_at = now + self.MIN_REQUEST_INTERVAL

        try: #ошибки сетевые сервера
            response = requests.get(url, headers=self.headers, params=params, timeout=timeout)#отправка гет запроса оп адресу с заголовком и параметром ,тайм аут в 5 сек и ожид в 15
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
