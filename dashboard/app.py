# =============================================================================
# Модуль: dashboard/app.py
# Назначение: Flask-приложение, API вакансий, исторической аналитики и служебной панели.
# Входные данные: HTTP-запросы, API hh.ru и локальные файлы с аналитическими данными.
# Выходные данные: HTML-страницы и JSON-ответы сайта.
# Зависимости: Flask, pandas, dashboard.services, src.analytics, src.parsers.
# Версия: 0.9
# =============================================================================
import pandas as pd
import os
import secrets
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import wraps
from logging.handlers import BufferingHandler
from pathlib import Path
from typing import Any, Callable
from flask import Flask, jsonify, request, send_file, session, redirect

from dashboard.profile import profile
from dashboard.services.data import ROOT, history_catalog
from dashboard.services.survey import survey_catalog
from dashboard.services.profession import analyse
from dashboard.services.watch_tokens import sign
from dashboard.services.salary import summary as salary_summary
from src.analytics.hh_analyzer import HHAnalyzer
from src.parsers.hh_api_client import HHApiClient

app = Flask(__name__, static_folder="static")
app.secret_key = os.environ.get("SDM_SESSION_SECRET") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get(
                      "SDM_COOKIE_SECURE", os.environ.get("SDM_HTTPS", "0")
                  ) == "1")
app.logger.addHandler(BufferingHandler(500))
app.register_blueprint(profile)
client = HHApiClient()
login_attempts = defaultdict(deque)


def developer_required(function: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not session.get("developer_authenticated"):
            if request.path.startswith("/api/"):
                return jsonify(error="Требуется служебный вход."), 401
            return redirect("/service/login")
        return function(*args, **kwargs)
    return wrapped


@app.get("/service/login")
def service_login() -> Any:
    return send_file(Path(__file__).parent / "service" / "login.html")


@app.get("/service/assets/service.css")
def service_styles() -> Any:
    return send_file(Path(__file__).parent / "service" / "service.css", mimetype="text/css")


@app.post("/service/login")
def service_login_submit() -> Any:
    from dashboard.service.auth import LOGIN, PASSWORD_HASH, verify_password
    payload = request.get_json(silent=True) or request.form
    username, password = payload.get("username", ""), payload.get("password", "")
    now = datetime.now(timezone.utc).timestamp()
    attempts = login_attempts[request.remote_addr or "unknown"]
    while attempts and now - attempts[0] > 600:
        attempts.popleft()
    if len(attempts) >= 8:
        return jsonify(error="Слишком много попыток. Подождите десять минут."), 429
    if secrets.compare_digest(username, LOGIN) and PASSWORD_HASH and verify_password(password):
        attempts.clear()
        session["developer_authenticated"] = True
        session.permanent = True
        return jsonify(ok=True)
    attempts.append(now)
    app.logger.warning("Неудачная попытка служебного входа")
    return jsonify(error="Неверный логин или пароль."), 401


@app.get("/service")
@developer_required
def service_dashboard() -> Any:
    return send_file(Path(__file__).parent / "service" / "panel.html")


@app.post("/service/logout")
def service_logout() -> Any:
    session.clear()
    return jsonify(ok=True)


@app.get("/api/service/diagnostics")
@developer_required
def service_diagnostics() -> Any:
    records = []
    for handler in app.logger.handlers:
        if isinstance(handler, BufferingHandler):
            records.extend(handler.buffer)
    return jsonify(status="Работает", python=os.sys.version.split()[0], timestamp=datetime.now(timezone.utc).isoformat(),
                   recent_logs=[{"time":datetime.fromtimestamp(r.created, timezone.utc).astimezone().isoformat(timespec="seconds"),
                                 "level":r.levelname,"message":r.getMessage()} for r in records[-200:]],
                   captured_events=[])


@app.get("/")
def home() -> Any:
    return app.send_static_file("index.html")


@app.get("/healthz")
def health_check() -> Any:
    return jsonify(status="ok")


@app.get("/api/vacancy-evidence")
def vacancy_evidence() -> Any:
    return send_file(ROOT / 'data/results/vacancy_evidence.json', mimetype='application/json')


@app.get("/api/history")
def history() -> Any:
    try:
        return jsonify(history_catalog())
    except (OSError, ValueError, KeyError, pd.errors.ParserError):
        app.logger.exception("Ошибка исторической выборки")
        return jsonify(error="Не удалось прочитать исторические данные."), 503


@app.get("/api/survey")
def survey() -> Any:
    try:
        return jsonify(survey_catalog())
    except (OSError, ValueError, KeyError):
        app.logger.exception('Ошибка загрузки Stack Overflow')
        return jsonify(error='Опрос временно недоступен.'), 503


@app.get("/api/vacancies")
def vacancies() -> Any:
    query = request.args.get("q", "").strip()
    area = request.args.get("area", "113")
    if not 1 <= len(query) <= 120 or area not in {"113", "1", "2"}:
        return jsonify(error="Введите запрос до 120 символов и выберите регион."), 400
    data = client.search_vacancies(query, area)
    if "error" in data:
        status = {"busy": 409, "rate_limit": 429, "timeout": 504}.get(data.get("error_code"), 502)
        return jsonify(data), status
    result = HHAnalyzer().analyze_profession_with_verdict(data, query)
    result["profession"] = analyse(data.get("items", []), result.get("vacancies", []))
    result["salary_groups"] = salary_summary(data.get("items", []))
    # Старое поле не должно смешивать несовместимые валюты и периоды.
    groups = result["salary_groups"]["groups"]
    result["median_salary"] = groups[0]["median"] if len(groups) == 1 else None
    result["snapshot_time"] = data.get("snapshot_time")
    for technology in result["profession"]["technologies"]:
        if len(technology["name"]) <= 200:
            technology["watch_token"] = sign(query, area, technology["name"])
    for key in ("partial_reason", "partial_message", "retry_after", "truncated_by_api", "result_limit", "from_cache"):
        result[key] = data.get(key)
    return jsonify(result)
