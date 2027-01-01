# =============================================================================
# Модуль: dashboard/public.py
# Назначение: Гостевой режим бесплатной версии и проверка готовности к запуску.
# Входные данные: Настройки сервера, принятый запрос, выпуск модели и словарь.
# Выходные данные: Ответы без регистрации, контроль нагрузки и доступности.
# Зависимости: Flask, dashboard.services.profession, стандартная библиотека.
# Версия: 1.0
# =============================================================================
"""Гостевой доступ к поиску без профилей, почтовых адресов и служебной панели."""

import os
import re
import secrets
from collections import OrderedDict, deque
from concurrent.futures import Future, TimeoutError as WaitTimeout
from hashlib import blake2b
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any, Callable
from urllib.parse import urlsplit

from flask import Flask, current_app, g, jsonify, redirect, request
from werkzeug.exceptions import HTTPException

from dashboard.services import forecast, profession, pir_activity


STATIC = frozenset({
    "brand/vekha.svg", "brand/izlom-glass.webp", "brand/izlom-user.glb", "brand/izlom-user-fallback.webp", "brand/izlom-logo.png", "css/editorial.css", "css/folio.css", "css/archive.css",
    "js/folio.js", "js/analytics.js", "js/izlom-loader.js", "images/vacancy-map-02.webp",
})
ROUTES = frozenset({"home","health_check","ready","vacancies","privacy","robots","sitemap","model_data","pir_activity_feed"})
PROFILE_ASSETS = frozenset({"js/account.js", "css/account.css"})
PROFILE_POST = frozenset({"profile.register", "profile.login", "profile.logout", "profile.email_contact",
                          "profile.request_code", "profile.verify_email", "profile.edit_reports", "profile.delete_account"})
CONTACT = re.compile(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+")
PRIVATE_QUERY = re.compile(r"@|(?:\d[ ().+–—-]*){7}|https?://|[\x00-\x1f\x7f]", re.I)


def public_mode() -> bool:
    return bool(current_app.config.get("SDM_PUBLIC"))


def accounts_enabled() -> bool:
    """Guest search is the default. Public personal data is an explicit opt-in."""
    return not public_mode() or bool(current_app.config.get("SDM_PUBLIC_ACCOUNTS"))


def yandex_verification() -> str:
    value = os.getenv("SDM_YANDEX_VERIFICATION", "").strip()
    if value and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise ValueError("Некорректный код Яндекс Вебмастера")
    return value


def origin() -> str:
    value = os.getenv("SDM_PUBLIC_ORIGIN", "").strip().rstrip("/")
    if not value:
        return ""
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.query or parsed.fragment
            or parsed.path or parsed.username or parsed.password or parsed.netloc != parsed.hostname
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", parsed.hostname)):
        raise ValueError("SDM_PUBLIC_ORIGIN должен содержать только https и домен")
    return value


def validate_hosted(app: Flask, host: str) -> None:
    if app.config["SDM_PUBLIC"] and not app.config.get("SDM_PUBLIC_ACCOUNTS") and os.getenv("VEKHA_MAIL_ENABLED", "0") != "0":
        raise RuntimeError("Почта отключена в гостевом режиме. Задайте VEKHA_MAIL_ENABLED=0.")
    if host in {"127.0.0.1", "localhost", "::1"}:
        return
    if not app.config["SDM_PUBLIC"]:
        raise RuntimeError("Для внешнего доступа запустите гостевой режим SDM_PUBLIC=1.")
    if os.getenv("SDM_HTTPS") != "1" or not app.config["SESSION_COOKIE_SECURE"]:
        raise RuntimeError("Для внешнего запуска нужны HTTPS и защищённые cookie.")
    if not origin() or not os.getenv("SDM_OPERATOR","").strip() or not CONTACT.fullmatch(os.getenv("SDM_CONTACT","")):
        raise RuntimeError("Задайте SDM_PUBLIC_ORIGIN, SDM_OPERATOR и SDM_CONTACT.")
    if not os.getenv("USER_AGENT_EMAIL","").strip() or not os.getenv("HH_ACCESS_TOKEN","").strip():
        raise RuntimeError("Заполните настройки зарегистрированного приложения hh.ru.")
    yandex_verification()
    if app.config.get("SDM_PUBLIC_ACCOUNTS"):
        # Never silently create a volatile database or collect addresses without
        # a configured delivery service. The operator must arrange compliant storage.
        from dashboard.services import report_mail
        folder = os.getenv("SDM_PROFILE_DIR", "").strip()
        if not folder or not Path(folder).is_absolute() or len(os.getenv("SDM_SESSION_SECRET", "")) < 32:
            raise RuntimeError("Для публичных профилей нужны постоянный SDM_PROFILE_DIR и SDM_SESSION_SECRET.")
        if not report_mail.enabled():
            raise RuntimeError("Публичные профили требуют настроенной подтверждаемой почты.")


def assets_ready() -> bool:
    root = Path(__file__).parent / "static"
    try:
        if not all((root / p).stat().st_size for p in (*STATIC, "index.html")):
            return False
        profile = profession.analyse([], [])
        return bool(profile["catalog_ready"] and profile["index_count"] == forecast.CATALOG_SIZE)
    except (OSError, ValueError, KeyError, TypeError):
        return False


class GuestSearch:
    """Объединяем совпадающие поиски. Остальные получают ограниченное время повтора."""
    def __init__(self) -> None:
        self.lock = Lock()
        self.salt = secrets.token_bytes(16)
        self.attempts = OrderedDict()
        self.pending = {}
        self.waiters = 0

    def admit(self, address: str) -> bool:
        now = monotonic()
        client = blake2b(address.encode(), key=self.salt, digest_size=16).digest()
        with self.lock:
            while self.attempts and next(iter(self.attempts.values()))[-1] <= now - 60:
                self.attempts.popitem(last=False)
            visits = self.attempts.get(client)
            if visits is None:
                if len(self.attempts) >= 4096:
                    return False
                visits = self.attempts[client] = deque()
            while visits and visits[0] <= now - 60:
                visits.popleft()
            if len(visits) >= 30:
                return False
            visits.append(now)
            self.attempts.move_to_end(client)
            return True

    def run(self, search: Callable, query: str, area: str) -> dict[str, Any]:
        key = (query, area)
        busy = {"error":"Идёт другой поиск. Повторите через несколько секунд.",
                "error_code":"busy", "retry_after":3}
        with self.lock:
            future = self.pending.get(key)
            if future is None:
                if self.pending:
                    return busy
                self.pending[key] = future = Future()
                leader = True
            else:
                if self.waiters >= 3:
                    return busy
                self.waiters += 1
                leader = False
        if not leader:
            try:
                return future.result(timeout=42)
            except WaitTimeout:
                return busy
            finally:
                with self.lock:
                    self.waiters -= 1
        try:
            result = search(query, area)
            future.set_result(result)
            return result
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                self.pending.pop(key, None)


def install(app: Flask) -> None:
    app.config["SDM_PUBLIC"] = os.getenv("SDM_PUBLIC", "0") == "1"
    app.config["SDM_PUBLIC_ACCOUNTS"] = os.getenv("SDM_PUBLIC_ACCOUNTS", "0") == "1"
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    app.extensions["guest_search"] = GuestSearch()

    @app.before_request
    def guard() -> Any:
        g.nonce = secrets.token_urlsafe(24)
        g.started = monotonic()
        name = (request.view_args or {}).get("filename") if request.endpoint == "static" else None
        if name in {"index.html", "privacy.html"}:
            return redirect("/" if name == "index.html" else "/privacy", code=302)
        if not public_mode():
            return None
        if (name in STATIC or (accounts_enabled() and name in PROFILE_ASSETS)) and request.method in ("GET", "HEAD"):
            return None
        if accounts_enabled() and (request.endpoint == "profile.current" and request.method in ("GET", "HEAD")
                                   or request.endpoint in PROFILE_POST and request.method == "POST"):
            supplied_origin = request.headers.get("Origin")
            if request.headers.get("Sec-Fetch-Site") == "cross-site" or (supplied_origin and origin() and supplied_origin != origin()):
                return jsonify(error="Запрос с другого сайта отклонён."), 403
            return None
        if request.endpoint not in ROUTES or request.method not in ("GET","HEAD"):
            return jsonify(error="Страница недоступна."), 404
        if request.endpoint == "vacancies":
            if request.method != "GET":
                return jsonify(error="Используйте поиск на сайте."), 405
            if (request.headers.get("Sec-Fetch-Site") == "cross-site"
                    or PRIVATE_QUERY.search(request.args.get("q",""))):
                return jsonify(error="Укажите только название профессии или технологии, без ссылок и контактов."), 400
            if not app.extensions["guest_search"].admit(request.remote_addr or "local"):
                return jsonify(error="Слишком много запросов. Подождите минуту.",error_code="rate_limit",
                               retry_after=60), 429, {"Retry-After":"60"}
        return None

    @app.after_request
    def protect(response: Any) -> Any:
        if public_mode():
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
                "form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'nonce-" + getattr(g,"nonce","") + "'")
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            if request.endpoint != "static":
                response.headers["Cache-Control"] = "no-store"
            if request.endpoint != "home" or not origin():
                response.headers["X-Robots-Tag"] = "noindex"
            if request.endpoint == "vacancies":
                elapsed = round(1000 * (monotonic() - getattr(g,"started",monotonic())))
                app.logger.info("search status=%d duration_ms=%d",response.status_code,elapsed)
                pir_activity.finish(getattr(g,"pir_event",None),response.status_code,getattr(g,"pir_search_data",None))
        return response

    @app.errorhandler(Exception)
    def unexpected(exc: Exception) -> Any:
        if isinstance(exc, HTTPException):
            return exc
        if not public_mode():
            raise exc
        app.logger.error("request failed endpoint=%s type=%s", request.endpoint, type(exc).__name__)
        return jsonify(error="Ответ временно недоступен. Повторите поиск позже."), 503
