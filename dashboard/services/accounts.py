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
    db_path = folder / "accounts.sqlite3"
    db = sqlite3.connect(db_path, timeout=10)
    if os.name != "nt":
        db_path.chmod(0o600)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, login TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user'
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pins (
            user_id INTEGER NOT NULL REFERENCES users(id), skill TEXT NOT NULL,
            PRIMARY KEY(user_id, skill)
        );
        CREATE TABLE IF NOT EXISTS emails (
            user_id INTEGER PRIMARY KEY REFERENCES users(id),
            address TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0, 1))
        );
        CREATE TABLE IF NOT EXISTS email_codes (
            user_id INTEGER PRIMARY KEY REFERENCES users(id),
            code_hash TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS watches (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            query TEXT NOT NULL, query_key TEXT NOT NULL, area TEXT NOT NULL,
            skill TEXT NOT NULL, skill_key TEXT NOT NULL,
            UNIQUE(user_id,query_key,area,skill_key)
        );
        CREATE TABLE IF NOT EXISTS weekly_snapshots (
            watch_id INTEGER NOT NULL REFERENCES watches(id) ON DELETE CASCADE,
            week TEXT NOT NULL, status TEXT NOT NULL, method TEXT NOT NULL,
            found INTEGER, total INTEGER, count INTEGER, di REAL,
            PRIMARY KEY(watch_id,week)
        );
        CREATE TABLE IF NOT EXISTS weekly_deliveries (
            user_id INTEGER NOT NULL REFERENCES users(id),
            week TEXT NOT NULL, status TEXT NOT NULL,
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
