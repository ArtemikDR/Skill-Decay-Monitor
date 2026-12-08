import pandas as pd
from flask import Flask, jsonify, request, send_file

from dashboard.profile import profile
from dashboard.services.data import ROOT, history_catalog
from dashboard.services.survey import survey_catalog
from dashboard.services.profession import analyse
from src.analytics.hh_analyzer import HHAnalyzer
from src.parsers.hh_api_client import HHApiClient

app = Flask(__name__, static_folder="static")
app.register_blueprint(profile)
client = HHApiClient()


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/vacancy-evidence")
def vacancy_evidence():
    return send_file(ROOT / 'data/results/vacancy_evidence.json', mimetype='application/json')


@app.get("/api/history")
def history():
    try:
        return jsonify(history_catalog())
    except (OSError, ValueError, KeyError, pd.errors.ParserError):
        app.logger.exception("Ошибка исторической выборки")
        return jsonify(error="Не удалось прочитать исторические данные."), 503


@app.get("/api/survey")
def survey():
    try:
        return jsonify(survey_catalog())
    except (OSError, ValueError, KeyError):
        app.logger.exception('Ошибка загрузки Stack Overflow')
        return jsonify(error='Опрос временно недоступен.'), 503


@app.get("/api/vacancies")
def vacancies():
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
    for key in ("partial_reason", "partial_message", "retry_after", "truncated_by_api", "result_limit", "from_cache"):
        result[key] = data.get(key)
    return jsonify(result)
