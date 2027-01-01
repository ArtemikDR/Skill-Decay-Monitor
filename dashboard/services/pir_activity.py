"""Ephemeral search-status feed. Never retain arbitrary query text, IP or account ID."""
import os
from collections import deque
from datetime import datetime, timezone
from secrets import compare_digest
from threading import Lock
from time import monotonic
from typing import Any

from dashboard.services import profession

LIMIT = 200
TTL = 30 * 60
REGIONS = {"113": "Россия", "1": "Москва", "2": "Санкт-Петербург"}
ROLES = {
    "разработчик": "Разработчик", "программист": "Программист", "инженер": "Инженер",
    "аналитик данных": "Аналитик данных", "системный аналитик": "Системный аналитик",
    "бизнес-аналитик": "Бизнес-аналитик", "data scientist": "Data scientist",
    "data engineer": "Data engineer", "devops engineer": "DevOps engineer",
    "ml engineer": "ML engineer", "frontend developer": "Frontend developer",
    "backend developer": "Backend developer", "fullstack developer": "Fullstack developer",
    "тестировщик": "Тестировщик", "qa engineer": "QA engineer",
    "дизайнер": "Дизайнер", "системный администратор": "Системный администратор",
}
ALLOWED_PREFIXES = ("разработчик", "программист", "инженер", "аналитик", "developer", "engineer")
ALLOWED_SUFFIXES = ("разработчик", "программист", "инженер", "developer", "engineer")
_lock = Lock()
_events: deque[dict[str, Any]] = deque(maxlen=LIMIT)


def authorized(header: str) -> bool:
    key = os.getenv("PIR_TELEMETRY_KEY", "")
    return len(key) >= 32 and compare_digest(header.encode(), ("Bearer " + key).encode())


def enabled() -> bool:
    return len(os.getenv("PIR_TELEMETRY_KEY", "")) >= 32


def safe_label(query: str) -> str:
    """Only output values originating from a curated role or the existing skill dictionary."""
    # Do not attempt to clean arbitrary names/contacts into a publishable string.
    q = profession.key(query)
    if q in ROLES:
        return ROLES[q]
    try:
        labels, _, _, _ = profession.read_vocabulary()
        if q in labels:
            return labels[q]
        for role in ALLOWED_PREFIXES:
            prefix = role + " "
            if q.startswith(prefix) and q[len(prefix):] in labels:
                return role.capitalize() + " " + labels[q[len(prefix):]]
        for role in ALLOWED_SUFFIXES:
            suffix = " " + role
            if q.endswith(suffix) and q[:-len(suffix)] in labels:
                return labels[q[:-len(suffix)]] + " " + role
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return "Другой запрос"


def _prune(now: float) -> None:
    while _events and _events[0]["_created"] < now - TTL:
        _events.popleft()


def start(query: str, area: str) -> dict[str, Any] | None:
    if not enabled():
        return None
    now = monotonic()
    event = {"_created": now, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "query": safe_label(query), "region": REGIONS.get(area, "Не указан"),
             "status": "searching", "vacancies": None, "cached": False, "duration_ms": None}
    with _lock:
        _prune(now)
        _events.append(event)
    return event


def finish(event: dict | None, code: int, data: dict | None = None) -> None:
    if event is None:
        return
    now = monotonic()
    data = data if isinstance(data, dict) else {}
    with _lock:
        event["status"] = ("cached" if data.get("from_cache") else "partial" if data.get("partial_reason")
                           else "done") if code == 200 else "busy" if code == 409 else "rate_limit" if code == 429 else "error"
        event["cached"] = bool(data.get("from_cache"))
        items = data.get("items")
        event["vacancies"] = len(items) if code == 200 and isinstance(items, list) else None
        event["duration_ms"] = max(0, round((now-event["_created"])*1000))
        _prune(now)


def snapshot() -> dict:
    with _lock:
        _prune(monotonic())
        # No request ID, IP, cookie, referrer, account ID, or raw input is returned.
        rows = [{k: v for k,v in x.items() if not k.startswith("_")} for x in reversed(_events)]
    return {"ok": True, "window_minutes": TTL//60, "limit": LIMIT, "requests": len(rows),
            "active": sum(x["status"]=="searching" for x in rows), "events": rows}
