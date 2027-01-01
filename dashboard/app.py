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

from flask import Response, g, render_template
from dashboard import public
from dashboard.profile import profile, report_offer
from dashboard.services.data import ROOT, history_catalog
from dashboard.services.survey import survey_catalog
from dashboard.services.profession import analyse
from dashboard.services import pir_activity
from src.analytics.hh_analyzer import HHAnalyzer
from src.parsers.hh_api_client import HHApiClient

app = Flask(__name__, static_folder="static", template_folder="static")
public.install(app)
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
    return render_template("index.html", public=public.public_mode(), nonce=g.nonce,
                           origin=public.origin() if public.public_mode() else "", accounts=public.accounts_enabled(),
                           yandex_verification=public.yandex_verification() if public.public_mode() and public.origin() else "")


@app.get("/privacy")
def privacy() -> Any:
    return render_template("privacy.html", public=public.public_mode(),
                           operator=os.getenv("SDM_OPERATOR",""), contact=os.getenv("SDM_CONTACT",""),
                           accounts=public.accounts_enabled())


@app.get("/data/forecast.csv")
def model_data() -> Any:
    from dashboard.services import forecast
    forecast.current()
    return send_file(forecast.CURRENT, as_attachment=True, download_name=f"izlom-2027-{forecast.CURRENT_VERSION}.csv",
                     mimetype="text/csv")


@app.get("/robots.txt")
def robots() -> Any:
    url = public.origin() if public.public_mode() else ""
    rules = "Disallow: /"
    if url:
        rules = "Disallow: /api/\nDisallow: /service\nSitemap: " + url + "/sitemap.xml"
    return Response("User-agent: *\n" + rules + "\n", mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap() -> Any:
    url = public.origin() if public.public_mode() else ""
    item = f"<url><loc>{url}/</loc></url>" if url else ""
    return Response('<?xml version="1.0" encoding="UTF-8"?>'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    + item + "</urlset>", mimetype="application/xml")


@app.get("/readyz")
def ready() -> Any:
    if not public.assets_ready():
        return jsonify(status="unavailable"), 503
    return jsonify(status="ready")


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


@app.get("/api/pir/activity")
def pir_activity_feed() -> Any:
    if not public.public_mode() or not pir_activity.authorized(request.headers.get("Authorization", "")):
        return jsonify(error="Недоступно."), 404
    return jsonify(pir_activity.snapshot())

@app.get("/api/vacancies")
def vacancies() -> Any:
    query = request.args.get("q", "").strip()
    area = request.args.get("area", "113")
    if not 1 <= len(query) <= 120 or area not in {"113", "1", "2"}:
        return jsonify(error="Введите запрос до 120 символов и выберите регион."), 400
    if public.public_mode():
        g.pir_event = pir_activity.start(query, area)
        data = app.extensions["guest_search"].run(client.search_vacancies, query, area)
        g.pir_search_data = data
    else:
        data = client.search_vacancies(query, area)
    if "error" in data:
        status = {"busy": 409, "rate_limit": 429, "timeout": 504, "budget": 504}.get(data.get("error_code"), 502)
        response = jsonify(data)
        if data.get("retry_after"):
            response.headers["Retry-After"] = str(data["retry_after"])
        return response, status
    result = HHAnalyzer().analyze_profession_with_verdict(data, query)
    result["profession"] = analyse(data.get("items", []), result.get("vacancies", []), query=query)
    if public.accounts_enabled():
        for technology in result["profession"]["technologies"]:
            technology["report_offer"] = report_offer(query, area, technology)
    for key in ("partial_reason", "partial_message", "retry_after", "truncated_by_api", "result_limit", "from_cache",
                "sample_started_at", "pages_fetched", "reused_pages"):
        result[key] = data.get(key)
    return jsonify(result)
