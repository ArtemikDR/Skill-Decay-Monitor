# =============================================================================
# Модуль: dashboard/services/accounts.py
# Назначение: Работа с локальной SQLite-базой профилей, сессий и избранного.
# Входные данные: Параметры профиля и операций с базой данных.
# Выходные данные: Соединения SQLite, хеши и результаты операций аккаунта.
# Зависимости: SQLite, стандартные библиотеки Python.
# Версия: 0.9
# =============================================================================
"""Локальное хранилище профилей, сессий и избранного."""

import os
import sqlite3
from hashlib import sha256
from pathlib import Path
from time import time

DEVELOPER = "GrandInquisitor"
SESSION_SECONDS = 7 * 24 * 60 * 60


def profile_dir() -> Path:
    configured = os.getenv("SDM_PROFILE_DIR")
    if configured:
        return Path(configured).resolve()
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "SkillDecayMonitor"
    return Path.home() / ".local" / "share" / "skill-decay-monitor"


def connect() -> sqlite3.Connection:
    folder = profile_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "accounts.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, login TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user'
        );
        CREATE TABLE IF NOT EXISTS account_consents (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            consented_at INTEGER NOT NULL,
            policy_version TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pins (
            user_id INTEGER NOT NULL REFERENCES users(id), skill TEXT NOT NULL,
            PRIMARY KEY(user_id, skill)
        );
        CREATE TABLE IF NOT EXISTS report_contacts (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            email TEXT NOT NULL, verified_at INTEGER, code_hash TEXT, deadline INTEGER,
            requested INTEGER
        );
        CREATE UNIQUE INDEX IF NOT EXISTS confirmed_mail
            ON report_contacts(email COLLATE NOCASE) WHERE verified_at IS NOT NULL;
        CREATE TABLE IF NOT EXISTS report_skills (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL
                REFERENCES report_contacts(user_id) ON DELETE CASCADE,
            query TEXT NOT NULL, area TEXT NOT NULL, skill TEXT NOT NULL,
            query_key TEXT NOT NULL, skill_key TEXT NOT NULL,
            added INTEGER NOT NULL, last_week INTEGER, last_count INTEGER,
            last_total INTEGER, last_index REAL,
            UNIQUE(user_id,query_key,area,skill_key)
        );
        CREATE TABLE IF NOT EXISTS report_deliveries (
            user_id INTEGER NOT NULL REFERENCES report_contacts(user_id) ON DELETE CASCADE,
            week INTEGER NOT NULL, status TEXT NOT NULL, updated INTEGER NOT NULL,
            PRIMARY KEY(user_id,week)
        );
        CREATE TABLE IF NOT EXISTS attempts (
            bucket TEXT PRIMARY KEY, start INTEGER NOT NULL, total INTEGER NOT NULL
        );
    """)
    return db


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def admit_attempt(db: sqlite3.Connection, bucket: str, limit: int, window: int = 900) -> bool:
    now = int(time())
    with db:
        db.execute("DELETE FROM attempts WHERE start <= ?", (now-window,))
        row = db.execute("""
            INSERT INTO attempts VALUES (?, ?, 1)
            ON CONFLICT(bucket) DO UPDATE SET total = total + 1
            WHERE total < ? RETURNING total
        """, (bucket, now, limit)).fetchone()
    return row is not None
