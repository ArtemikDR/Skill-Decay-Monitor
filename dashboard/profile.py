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
from dashboard.services import report_mail
from dashboard.services.profession import key
from itsdangerous import URLSafeTimedSerializer, BadData
from flask import current_app
from dashboard import public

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
    if public.public_mode() and g.user and not g.db.execute(
        "SELECT 1 FROM account_consents WHERE user_id=?", (g.user["id"],)
    ).fetchone():
        g.user = None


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
        contact = g.db.execute("SELECT email, verified_at FROM report_contacts WHERE user_id=?",
                               (g.user["id"],)).fetchone()
        user["email"] = contact["email"] if contact else None
        user["verified"] = bool(contact and contact["verified_at"])
        user["reports"] = [dict(row) for row in g.db.execute("""
            SELECT id,query,area,skill FROM report_skills WHERE user_id=? ORDER BY id
        """, (g.user["id"],))]
    response = jsonify(user=user, pins=keys, csrf=digest("csrf:" + g.token), mail_ready=report_mail.enabled())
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
    email = report_mail.address(request.get_json().get("email"))
    if not email:
        return jsonify(error="Укажите корректный адрес электронной почты."), 400
    consent = request.get_json().get("consent") in (True, "1")
    if public.public_mode() and not consent:
        return jsonify(error="Для регистрации необходимо согласие на обработку данных."), 400
    hashed = generate_password_hash(password)
    try:
        with g.db:
            user = g.db.execute("""
                INSERT INTO users(login,password_hash) VALUES (?,?) RETURNING id,login,role
            """, (login, hashed)).fetchone()
            g.db.execute("INSERT INTO report_contacts(user_id,email) VALUES (?,?)", (user["id"], email))
            if consent:
                g.db.execute("INSERT INTO account_consents VALUES (?,?,'privacy-v1')", (user["id"], int(time())))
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
    if public.public_mode() and not g.db.execute(
        "SELECT 1 FROM account_consents WHERE user_id=?", (user["id"],)
    ).fetchone():
        return jsonify(error="Этот локальный аккаунт не активирован для публичного сайта."), 403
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


def offers() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.secret_key, salt="vekha-report-skill-v1")


def report_offer(query: str, area: str, technology: dict[str, Any]) -> str | None:
    skill = technology["name"]
    if not all(s.isprintable() and 0 < len(s) <= 120 for s in (query, skill)):
        return None
    return offers().dumps([query, area, skill, technology["decay_index"] if technology["valid"] else None])


@profile.post("/email")
def email_contact() -> Any:
    if g.user is None:
        return jsonify(error="Войдите в профиль."), 401
    email = report_mail.address(request.get_json().get("email"))
    if not email:
        return jsonify(error="Проверьте адрес почты."), 400
    with g.db:
        changed = g.db.execute("""
            INSERT INTO report_contacts(user_id,email) VALUES (?,?)
            ON CONFLICT(user_id) DO UPDATE SET email=excluded.email,code_hash=NULL,deadline=NULL
            WHERE verified_at IS NULL
        """, (g.user["id"], email))
        if not changed.rowcount:
            return jsonify(error="Адрес уже подтверждён."), 409
    return state()


@profile.post("/request-code")
def request_code() -> Any:
    if g.user is None:
        return jsonify(error="Войдите в профиль."), 401
    if not report_mail.enabled():
        return jsonify(error="Отправка писем пока не подключена."), 503
    uid, now = g.user["id"], int(time())
    contact = g.db.execute("SELECT email FROM report_contacts WHERE user_id=? AND verified_at IS NULL",
                           (uid,)).fetchone()
    if not contact:
        return jsonify(error="Проверьте адрес в профиле."), 409
    email = contact["email"]
    for bucket, limit in (("address:"+digest(email.casefold()), 3), ("ip:"+digest(request.remote_addr or ""), 8),
                          ("user:"+str(uid), 4)):
        if not admit_attempt(g.db, "mail:"+bucket, limit):
            return jsonify(error="Слишком много запросов. Повторите через 15 минут."), 429
    code = secrets.token_hex(6).upper()
    with g.db:
        claimed = g.db.execute("""
            UPDATE report_contacts SET code_hash=?, deadline=?, requested=?
            WHERE user_id=? AND email=? AND verified_at IS NULL AND (requested IS NULL OR requested<=?)
        """, (digest(code), now+900, now, uid, email, now-60))
        if not claimed.rowcount:
            return jsonify(error="Подождите минуту перед повторным запросом."), 429
    try:
        report_mail.send(email, "Излом · подтверждение почты",
                         f"Код подтверждения почты в Изломе\n\n{code}\n\nВведите его в профиле в течение 15 минут. "
                         "Никому не сообщайте код. Если вы не запрашивали его, проигнорируйте письмо.")
    except (OSError, ValueError):
        with g.db:
            g.db.execute("UPDATE report_contacts SET code_hash=NULL WHERE user_id=? AND code_hash=?",
                         (uid, digest(code)))
        return jsonify(error="Не удалось отправить код. Повторите позже."), 503
    return state()


@profile.post("/verify")
def verify_email() -> Any:
    if g.user is None:
        return jsonify(error="Войдите в профиль."), 401
    uid, code = g.user["id"], request.get_json().get("code")
    if not admit_attempt(g.db, "confirm:"+str(uid), 8):
        return jsonify(error="Слишком много попыток. Повторите через 15 минут."), 429
    if not isinstance(code, str) or not re.fullmatch(r"[a-fA-F0-9]{12}", code.strip()):
        return jsonify(error="Введите код из письма."), 400
    now = int(time())
    try:
        with g.db:
            verified = g.db.execute("""
                UPDATE report_contacts SET verified_at=?, code_hash=NULL, deadline=NULL
                WHERE user_id=? AND verified_at IS NULL AND code_hash=? AND deadline>?
            """, (now, uid, digest(code.strip().upper()), now))
            if not verified.rowcount:
                return jsonify(error="Код недействителен или истёк."), 400
    except sqlite3.IntegrityError:
        return jsonify(error="Адрес уже подтверждён в другом профиле."), 409
    return state()


@profile.post("/reports")
def edit_reports() -> Any:
    if g.user is None:
        return jsonify(error="Войдите в профиль."), 401
    uid, data = g.user["id"], request.get_json()
    if "remove" in data:
        if type(data["remove"]) is not int or not 0 < data["remove"] < 2**63:
            return jsonify(error="Проверьте выбранный навык."), 400
        with g.db:
            g.db.execute("DELETE FROM report_skills WHERE user_id=? AND id=?", (uid, data["remove"]))
        return state()
    token = data.get("offer")
    if not isinstance(token, str):
        return jsonify(error="Выберите навык из результатов поиска."), 400
    try:
        query, area, skill, index = offers().loads(token, max_age=86400)
    except BadData:
        return jsonify(error="Обновите результаты поиска и выберите навык ещё раз."), 400
    if not g.db.execute("SELECT 1 FROM report_contacts WHERE user_id=?", (uid,)).fetchone():
        return jsonify(error="Сначала укажите почту в профиле."), 409
    with g.db:
        g.db.execute("BEGIN IMMEDIATE")
        count = g.db.execute("SELECT count(*) FROM report_skills WHERE user_id=?", (uid,)).fetchone()[0]
        if count >= 30:
            return jsonify(error="В отчёте уже 30 навыков. Уберите один в профиле."), 409
        g.db.execute("""
            INSERT OR IGNORE INTO report_skills(user_id,query,area,skill,query_key,skill_key,added,last_index)
            VALUES (?,?,?,?,?,?,?,?)
        """, (uid, query, area, skill, key(query), key(skill), int(time()), index))
    return state()


@profile.post("/delete")
def delete_account() -> Any:
    if g.user is None:
        return jsonify(error="Войдите в профиль."), 401
    uid = g.user["id"]
    password = request.get_json().get("password")
    if not isinstance(password, str) or not 1 <= len(password) <= 128:
        return jsonify(error="Введите пароль."), 400
    if not admit_attempt(g.db, "delete:"+str(uid), 5):
        return jsonify(error="Слишком много попыток. Повторите через 15 минут."), 429
    row = g.db.execute("SELECT password_hash FROM users WHERE id=?", (uid,)).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify(error="Неверный пароль."), 400
    with g.db:
        g.db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        g.db.execute("DELETE FROM pins WHERE user_id=?", (uid,))
        g.db.execute("DELETE FROM users WHERE id=?", (uid,))
    return change_session(None)
