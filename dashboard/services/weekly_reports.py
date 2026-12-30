# =============================================================================
# Модуль: dashboard/services/weekly_reports.py
# Назначение: Недельные доли вакансий и отдельные изменения индекса по навыкам.
# Входные данные: Подтверждённые подписки SQLite, результаты hh.ru, таблица DI.
# Выходные данные: Одно письмо на профиль за полную неделю, состояние доставки.
# Зависимости: SQLite, HHApiClient, dashboard.services.profession, report_mail.
# Версия: 1.0
# =============================================================================
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Thread
from time import sleep, time
from typing import Any

from dashboard.services import report_mail
from dashboard.services.accounts import connect
from dashboard.services.profession import analyse, key
from src.parsers.hh_api_client import HHApiClient

REGIONS = {"113": "Вся Россия", "1": "Москва", "2": "Санкт-Петербург"}
MSK = timezone(timedelta(hours=3))
WEEK = 7 * 86400
log = logging.getLogger(__name__)


def interval(now: int) -> tuple[datetime, datetime]:
    today = datetime.fromtimestamp(now, MSK)
    end = (today - timedelta(days=today.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return end - timedelta(days=7), end


def sample(client: HHApiClient, query: str, area: str) -> dict[str, Any]:
    data = client.search_vacancies(query, area)
    if data.get("error") or data.get("partial_reason") or data.get("truncated_by_api"):
        return {"error": "Выборка hh.ru недоступна или неполна. Изменение не рассчитываем."}
    items = data.get("items")
    if not items:
        return {"error": "Нет доступных вакансий за неделю. Долю рассчитать нельзя."}
    result = analyse(items, [{} for _ in items])
    if not result["catalog_ready"]:
        log.warning("Недельный замер пропущен из-за недоступности каталога технологий")
        return {"error": "Справочник технологий недоступен. Долю и изменение не рассчитываем."}
    return {"total": len(items), "model": result["momentum_model"], "skills": {key(t["name"]): t for t in result["technologies"]}}


def fmt(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def letter(rows: list[sqlite3.Row], week: int, samples: dict) -> tuple[str, str, list]:
    start = datetime.fromtimestamp(week, MSK)
    dates = f"{start:%d.%m.%Y} — {start+timedelta(days=6):%d.%m.%Y}"
    lines = ["Излом · ваши навыки за неделю", dates, ""]
    updates = []
    previous = None
    for row in rows:
        group = (row["query_key"], row["area"])
        if group != previous:
            lines.extend(["", row["query"] + " · " + REGIONS[row["area"]]])
            previous = group
        result = samples[group]
        if "error" in result:
            lines.append(row["skill"] + " — " + result["error"])
            continue
        tech = result["skills"].get(row["skill_key"], {})
        count, total = tech.get("count", 0), result["total"]
        current = tech.get("decay_index") if tech.get("valid") else None
        share = 100 * count / total
        lines.append(f'{row["skill"]} — {count} из {total} вакансий ({fmt(share)}%).')
        if row["last_week"] == week - WEEK and row["last_total"]:
            delta = round(share - 100 * row["last_count"] / row["last_total"], 2)
            if delta:
                change = "выросла" if delta > 0 else "снизилась"
                lines.append(f"  Доля {change} на {fmt(abs(delta))} п. п. за неделю.")
            else:
                lines.append("  Доля за неделю не изменилась.")
        else:
            lines.append("  Для сравнения нужна предыдущая полная неделя.")
        old = row["last_index"]
        if (old is not None and current is not None and round(old, 2) != round(current, 2)
                and row["last_week"] in (None, week-WEEK)):
            direction = "вырос" if current > old else "снизился"
            since = " с момента добавления" if row["last_week"] is None else ""
            lines.append(f"  Decay Index {direction}{since} с {fmt(old)} до {fmt(current)} балла.")
            if result.get("model"):
                lines.append(f"  Модель {result['model']}. Веса индекса 1/99/0. При сравнении со старой формулой разница может быть вызвана пересчётом.")
        updates.append((week, count, total, current, row["id"]))
    lines.extend(["", "Доля считается среди доступных вакансий hh.ru, опубликованных за указанную неделю. "
                  "Наличие навыка определяем по тегам и тексту. Изменение индекса показываем отдельно, "
                  "только при обновлении оценки технологии.",
                  "", "Изменить подписку можно в Изломе в разделе «Профиль». "
                  "Чтобы отключить письма, уберите все навыки из отчёта."])
    return "Излом · отчёт по навыкам за " + dates, "\n".join(lines), updates


def subscriptions(db: sqlite3.Connection, uid: int, cutoff: int, require_consent: bool = False) -> list[sqlite3.Row]:
    return db.execute("""
        SELECT s.*,c.email FROM report_skills s JOIN report_contacts c USING(user_id)
        WHERE s.user_id=? AND c.verified_at<=? AND s.added<=?
        AND (?=0 OR EXISTS (SELECT 1 FROM account_consents a WHERE a.user_id=s.user_id))
        ORDER BY s.query_key,s.area,s.skill_key
    """, (uid, cutoff, cutoff, int(require_consent))).fetchall()


def run(now: int | None = None, require_consent: bool = False) -> int:
    if not report_mail.enabled():
        return 0
    now = int(time()) if now is None else now
    start, end = interval(now)
    cutoff = int(end.timestamp()) + 9 * 3600
    if now < cutoff:
        return 0
    week = int(start.timestamp())
    client = HHApiClient(publication_window=(start.isoformat(), (end-timedelta(seconds=1)).isoformat()))
    samples: dict = {}
    sent = 0
    with closing(connect()) as db:
        users = db.execute("""
            SELECT DISTINCT s.user_id FROM report_skills s JOIN report_contacts c USING(user_id)
            WHERE c.verified_at<=? AND s.added<=? AND NOT EXISTS (
                SELECT 1 FROM report_deliveries d WHERE d.user_id=s.user_id AND d.week=?
                    AND (d.status!='failed' OR d.updated>?)
            )
        """, (cutoff, cutoff, week, now-3600)).fetchall()
        for user in users:
            uid = user["user_id"]
            rows = subscriptions(db, uid, cutoff, require_consent)
            if not rows:
                continue
            for row in rows:
                group = (row["query_key"], row["area"])
                if group not in samples:
                    samples[group] = sample(client, row["query"], row["area"])
            subject, body, updates = letter(rows, week, samples)
            with db:
                db.execute("BEGIN IMMEDIATE")
                # Проверяем отписку ещё раз после сетевого запроса.
                if rows != subscriptions(db, uid, cutoff, require_consent):
                    continue
                claim = db.execute("""
                    INSERT INTO report_deliveries VALUES (?,?,'sending',?)
                    ON CONFLICT(user_id,week) DO UPDATE SET status='sending',updated=excluded.updated
                    WHERE status='failed' AND updated<=?
                """, (uid, week, now, now-3600))
                if not claim.rowcount:
                    continue
            try:
                report_mail.send(rows[0]["email"], subject, body)
            except (OSError, ValueError):
                with db:
                    db.execute("UPDATE report_deliveries SET status='failed' WHERE user_id=? AND week=?",
                               (uid, week))
                log.warning("Не удалось доставить недельный отчёт")
                continue
            with db:
                db.executemany("""
                    UPDATE report_skills SET last_week=?,last_count=?,last_total=?,last_index=? WHERE id=?
                """, updates)
                db.execute("UPDATE report_deliveries SET status='sent' WHERE user_id=? AND week=?", (uid, week))
            sent += 1
    return sent


def start_scheduler(require_consent: bool = False) -> None:
    def poll() -> None:
        while True:
            try:
                run(require_consent=require_consent)
            except Exception:
                log.error("Не удалось завершить сбор недельных отчётов")
            sleep(900)

    if report_mail.enabled():
        Thread(target=poll, name="vekha-weekly", daemon=True).start()
