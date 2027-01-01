# =============================================================================
# Модуль: scripts/subscription_test.py
# Назначение: Локальная имитация периодов подписки без подключения к оплате.
# Входные данные: Явный тестовый каталог, логин и параметры тестового события.
# Выходные данные: Только тестовые права и сведения о сроке доступа.
# Зависимости: dashboard.services.accounts, dashboard.services.subscriptions.
# Версия: 0.9
# =============================================================================
"""Запуск из корня проекта через python -m scripts.subscription_test."""

import argparse
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from time import time
from typing import Any

from dashboard.services import accounts
from dashboard.services import subscriptions as plans


def init() -> Path:
    """Создаёт новый стенд. Существующую рабочую базу не открывает."""
    folder = Path(tempfile.mkdtemp(prefix=plans.TEST_PREFIX)).resolve()
    os.environ["SDM_PROFILE_DIR"] = str(folder)
    with closing(accounts.connect()) as db, db:
        plans.ensure_schema(db)
        db.execute(f"PRAGMA main.application_id={plans.TEST_APP_ID}")
    return folder


def _record(db: sqlite3.Connection, user_id: int, kind: str, event: str,
            contract: str, starts: int) -> None:
    if not plans.is_test_db(db):
        raise ValueError("Разрешены только события в отдельной тестовой базе.")
    if kind not in ("grant", "refund") or not 0 <= starts < 253402300800 - plans.PERIOD_SECONDS:
        raise ValueError("Неверный тип события или начало периода.")
    if not all(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value) for value in (event, contract)):
        raise ValueError("Проверьте идентификаторы события и подписки.")
    db.execute("""
        INSERT INTO test_subscriptions(contract, user_id) VALUES (?, ?)
        ON CONFLICT(contract) DO NOTHING
    """, (contract, user_id))
    owner = db.execute("SELECT user_id FROM test_subscriptions WHERE contract=?", (contract,)).fetchone()
    if owner[0] != user_id:
        raise ValueError("Эта тестовая подписка принадлежит другому профилю.")
    first = db.execute("SELECT starts FROM test_subscription_events WHERE contract=? LIMIT 1",
                       (contract,)).fetchone()
    if first and (starts - first[0]) % plans.PERIOD_SECONDS:
        raise ValueError("Начало периода не совпадает с сеткой 30-дневных периодов подписки.")
    db.execute("""
        INSERT INTO test_subscription_events(event_id, contract, starts, kind, amount_kopecks, received)
        VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(event_id) DO NOTHING
    """, (event, contract, starts, kind, plans.PRICE_KOPECKS, int(time())))
    stored = db.execute("""
        SELECT contract, starts, kind FROM test_subscription_events WHERE event_id=?
    """, (event,)).fetchone()
    if tuple(stored) != (contract, starts, kind):
        raise ValueError("Это событие уже было записано с другими параметрами.")


def run(args: argparse.Namespace) -> dict[str, Any]:
    path = plans.checked_test_file(args.test_dir)
    os.environ["SDM_SUBSCRIPTION_MODE"] = "test"
    os.environ["SDM_PROFILE_DIR"] = str(args.test_dir)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        if not plans.is_test_db(db):
            raise ValueError("В базе отсутствует отметка тестового стенда.")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        user = db.execute("SELECT id FROM users WHERE login=?", (args.login,)).fetchone()
        if user is None:
            raise ValueError("Сначала зарегистрируйте профиль на тестовом стенде.")
        if args.action == "cancel":
            return plans.cancel(db, user[0])
        if args.action in ("grant", "refund"):
            _record(db, user[0], args.action, args.event, args.contract, args.starts)
        return plans.entitlement(db, user[0])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init", help="Создать новый отдельный тестовый каталог")
    for action in ("grant", "refund", "cancel", "status"):
        command = actions.add_parser(action)
        command.add_argument("--test-dir", type=Path, required=True)
        command.add_argument("--login", required=True)
        if action in ("grant", "refund"):
            command.add_argument("--event", required=True, help="Уникальный идентификатор события")
            command.add_argument("--contract", required=True, help="Идентификатор тестовой подписки")
            command.add_argument("--starts", type=int, required=True, help="Начало периода в Unix-секундах")
    args = parser.parse_args()
    try:
        if args.action == "init":
            print(init())
        else:
            print(json.dumps(run(args)))
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
