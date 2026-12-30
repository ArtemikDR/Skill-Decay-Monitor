# =============================================================================
# Модуль: dashboard/services/subscriptions.py
# Назначение: Серверные права профилей и изолированные учебные периоды Pro.
# Входные данные: Соединение SQLite и идентификатор пользователя из сессии.
# Выходные данные: Тариф, лимит сохранённых поисков и срок доступа.
# Зависимости: SQLite и стандартная библиотека Python.
# Версия: 0.9
# =============================================================================
"""Тестовые события не дают платных прав в обычном хранилище."""

import os
import re
import sqlite3
import tempfile
from pathlib import Path
from time import time
from typing import Any

PRICE_KOPECKS = 29_900
PERIOD_SECONDS = 30 * 24 * 60 * 60
TEST_PREFIX = "sdm-subscriptions-test-"
TEST_APP_ID = 0x53444D54  # SDMT, только для новой базы из scripts.subscription_test.


def ensure_schema(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS test_subscriptions (
            contract TEXT PRIMARY KEY NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            cancelled_at INTEGER
        )
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS test_subscriptions_user ON test_subscriptions(user_id)
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS test_subscription_events (
            event_id TEXT PRIMARY KEY NOT NULL,
            contract TEXT NOT NULL REFERENCES test_subscriptions(contract) ON DELETE CASCADE,
            starts INTEGER NOT NULL CHECK (starts >= 0),
            kind TEXT NOT NULL CHECK (kind IN ('grant', 'refund')),
            amount_kopecks INTEGER NOT NULL CHECK (amount_kopecks = 29900),
            received INTEGER NOT NULL
        )
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS test_subscription_period
        ON test_subscription_events(contract, kind, starts)
    """)


def checked_test_file(folder: Path) -> Path:
    """Разрешён только прямой дочерний каталог временной папки, без ссылок."""
    base = Path(tempfile.gettempdir()).resolve()
    if (folder.parent != base or not re.fullmatch(TEST_PREFIX + r"[a-z0-9_]{8}", folder.name)
            or folder.resolve(strict=True) != folder):
        raise ValueError("Нужен отдельный каталог, созданный командой init.")
    path = folder / "accounts.sqlite3"
    if not path.is_file() or path.resolve(strict=True) != path or path.stat().st_nlink != 1:
        raise ValueError("Нужен отдельный файл тестовых профилей.")
    return path


def is_test_db(db: sqlite3.Connection) -> bool:
    if os.getenv("SDM_SUBSCRIPTION_MODE") != "test":
        return False
    try:
        path = checked_test_file(Path(os.environ["SDM_PROFILE_DIR"]))
        main = next(row[2] for row in db.execute("PRAGMA database_list") if row[1] == "main")
        return Path(main) == path and db.execute("PRAGMA main.application_id").fetchone()[0] == TEST_APP_ID
    except (OSError, KeyError, ValueError):
        return False


def entitlement(db: sqlite3.Connection, user_id: int | None) -> dict[str, Any]:
    """Доступ действует в полуинтервале [начало, начало + 30 дней)."""
    test = is_test_db(db)
    free = dict(plan="free", search_limit=1, expires=None, test=test,
                can_renew=False, cancelled=False)
    if user_id is None or not test:
        return free
    now = int(time())
    # Возврат закрывает конкретный период независимо от порядка доставки событий.
    row = db.execute("""
        SELECT e.starts, s.cancelled_at
        FROM test_subscriptions AS s
        JOIN test_subscription_events AS e ON e.contract=s.contract
        WHERE s.user_id=? AND e.kind='grant' AND e.starts>? AND e.starts<=?
          AND (s.cancelled_at IS NULL OR e.starts<=s.cancelled_at)
          AND NOT EXISTS (
              SELECT 1 FROM test_subscription_events AS r
              WHERE r.contract=e.contract AND r.kind='refund' AND r.starts=e.starts
          )
        ORDER BY e.starts DESC, s.contract LIMIT 1
    """, (user_id, now - PERIOD_SECONDS, now)).fetchone()
    if row is None:
        return free
    return dict(plan="pro", search_limit=10, expires=row[0] + PERIOD_SECONDS,
                test=True, can_renew=False, cancelled=row[1] is not None)


def cancel(db: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    """Сохраняет начатый период. Транзакцией управляет вызывающая сторона."""
    if is_test_db(db):
        db.execute("""
            UPDATE test_subscriptions SET cancelled_at=?
            WHERE user_id=? AND cancelled_at IS NULL
        """, (int(time()), user_id))
    return entitlement(db, user_id)
