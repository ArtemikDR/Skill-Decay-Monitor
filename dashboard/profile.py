# =============================================================================
# Модуль: dashboard/profile.py
# Назначение: API регистрации, входа, выхода и сохранённых навыков пользователя.
# Входные данные: JSON-запросы, cookie сессии и локальная база SQLite.
# Выходные данные: JSON-ответы, cookie сессии и записи профиля.
# Зависимости: Flask, SQLite, dashboard.services.accounts, dashboard.services.survey.
# Версия: 0.9
# =============================================================================
"""Вход, регистрация и подборки навыков."""

import os
import re
import secrets
import sqlite3
from typing import Any
from hmac import compare_digest
from time import time

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from dashboard.services.accounts import DEVELOPER, SESSION_SECONDS, admit_attempt, connect, digest
from dashboard.services.survey import survey_catalog

profile = Blueprint("profile", __name__, url_prefix="/api/profile")
COOKIE = "sdm_session"
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(32))


@profile.before_request
def prepare() -> Any:
    token = request.cookies.get(COOKIE, "")
    g.token = token if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else secrets.token_urlsafe(32)
    if request.method == "POST":
        request.max_content_length = 8192
        supplied = request.headers.get("X-CSRF-Token", "")
        if not re.fullmatch(r"[a-f0-9]{64}", supplied) or not compare_digest(supplied, digest("csrf:" + g.token)):
            return jsonify(error="Обновите страницу и повторите действие."), 403
        if not request.is_json or not isinstance(request.get_json(silent=True), dict):
            return jsonify(error="Неверный формат запроса."), 400
    g.db = connect()
    g.user = g.db.execute("""
        SELECT u.id, u.login, u.role FROM users u JOIN sessions s ON u.id=s.user_id
        WHERE s.token_hash=? AND s.expires>?
    """, (digest(g.token), int(time()))).fetchone()


@profile.errorhandler(413)
def payload_too_large(_error: Any) -> Any:
    return jsonify(error="Слишком большой запрос."), 413


@profile.teardown_request
def close(_error: Any) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


@profile.after_request
def private_response(response: Any) -> Any:
    response.headers["Cache-Control"] = "no-store"
    return response


def state() -> Any:
    user = None
    keys = []
    if g.user is not None:
        user = {"login": g.user["login"], "role": g.user["role"]}
        rows = g.db.execute("SELECT skill FROM pins WHERE user_id=? ORDER BY rowid", (g.user["id"],))
        keys = [row["skill"] for row in rows]
    response = jsonify(user=user, pins=keys, csrf=digest("csrf:" + g.token))
    if request.cookies.get(COOKIE) != g.token:
        response.set_cookie(COOKIE, g.token, max_age=SESSION_SECONDS, httponly=True,
                            secure=request.is_secure or os.getenv("SDM_HTTPS") == "1",
                            samesite="Lax", path="/")
    return response


def change_session(user: Any) -> Any:
    now = int(time())
    with g.db:
        g.db.execute("DELETE FROM sessions WHERE token_hash=? OR expires<=?", (digest(g.token), now))
        g.token = secrets.token_urlsafe(32)
        if user is not None:
            g.db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                         (digest(g.token), user["id"], now + SESSION_SECONDS))
    g.user = user
    return state()


@profile.get("")
def current() -> Any:
    return state()


def credentials() -> tuple[str, str]:
    data = request.get_json()
    login, password = data.get("login"), data.get("password")
    if not isinstance(login, str) or not re.fullmatch(r"[a-zA-Z0-9_]{3,32}", login):
        return "", ""
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return "", ""
    return login, password


@profile.post("/register")
def register() -> Any:
    login, password = credentials()
    if not login:
        return jsonify(error="Логин: 3–32 латинские буквы, цифры или _. Пароль: 12–128 символов."), 400
    if not admit_attempt(g.db, "register:" + digest(request.remote_addr or ""), 8):
        return jsonify(error="Слишком много регистраций. Повторите через 15 минут."), 429
    if login.casefold() == DEVELOPER.casefold():
        return jsonify(error="Этот логин занят."), 409
    hashed = generate_password_hash(password)
    try:
        with g.db:
            user = g.db.execute("""
                INSERT INTO users(login,password_hash) VALUES (?,?) RETURNING id,login,role
            """, (login, hashed)).fetchone()
    except sqlite3.IntegrityError:
        return jsonify(error="Этот логин занят."), 409
    return change_session(user)


@profile.post("/login")
def login() -> Any:
    name, password = credentials()
    if not name:
        return jsonify(error="Проверьте логин и пароль."), 401
    if not admit_attempt(g.db, "login:" + digest(request.remote_addr or ""), 20):
        return jsonify(error="Слишком много попыток входа. Повторите через 15 минут."), 429
    if not admit_attempt(g.db, "name:" + digest(name.lower()), 12):
        return jsonify(error="Слишком много попыток входа. Повторите через 15 минут."), 429
    user = g.db.execute("SELECT * FROM users WHERE login=?", (name,)).fetchone()
    valid = check_password_hash(user["password_hash"] if user else DUMMY_HASH, password)
    if user is None or not valid:
        return jsonify(error="Проверьте логин и пароль."), 401
    return change_session(user)


@profile.post("/logout")
def logout() -> Any:
    return change_session(None)


@profile.post("/pins")
def pins() -> Any:
    if g.user is None:
        return jsonify(error="Войдите в профиль."), 401
    data = request.get_json()
    key, saved = data.get("key"), data.get("saved")
    if not isinstance(key, str) or not isinstance(saved, bool):
        return jsonify(error="Неверный формат навыка."), 400
    if saved and not any(item["key"] == key for item in survey_catalog()):
        return jsonify(error="Навык отсутствует в атласе."), 400
    with g.db:
        if saved:
            g.db.execute("INSERT OR IGNORE INTO pins VALUES (?, ?)", (g.user["id"], key))
        else:
            g.db.execute("DELETE FROM pins WHERE user_id=? AND skill=?", (g.user["id"], key))
    return state()
