"""Недельные агрегаты и одно письмо на подтверждённый профиль."""
import os
import csv
from collections import defaultdict
from hashlib import sha256
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from dashboard.services.accounts import connect
from dashboard.services.profession import analyse, key, FILE, observed_catalog
from dashboard.services import report_mail

MOSCOW = ZoneInfo("Europe/Moscow")
REGIONS = {"113": "Вся Россия", "1": "Москва", "2": "Санкт-Петербург"}


def completed_week(now=None):
    today = (now or datetime.now(MOSCOW)).astimezone(MOSCOW).date()
    end = today - timedelta(days=today.weekday())
    return end - timedelta(days=7), end - timedelta(days=1)


def collect(client, query, area, start, end):
    def timestamp(day, clock):
        return datetime.combine(day, clock, MOSCOW).strftime("%Y-%m-%dT%H:%M:%S%z")
    result = client.search_period(query, area, timestamp(start, time.min),
                                  timestamp(end + timedelta(days=1), time.min))
    items = result.get("items", [])
    found = result.get("found")
    complete = ("error" not in result and not result.get("partial_reason")
                and not result.get("truncated_by_api") and type(found) is int
                and found == len(items))
    if not complete:
        return "unavailable", found if type(found) is int else None, None, {}
    # HH округляет границы запроса до пяти минут. Отбрасываем саму
    # следующую полночь, чтобы соседние недели не пересекались.
    selected = []
    for item in items:
        try:
            published = datetime.fromisoformat(item["published_at"]).astimezone(MOSCOW).date()
        except (KeyError, ValueError, TypeError):
            return "unavailable", found, None, {}
        if start <= published <= end:
            selected.append(item)
    items = selected
    technologies = analyse(items, [{} for _ in items])["technologies"]
    return ("complete" if items else "empty"), found, len(items), {key(t["name"]): t for t in technologies}


def method_version():
    # Изменившиеся правила извлечения/справочник делают недельные доли несопоставимыми.
    try:
        with FILE.open(encoding="utf-8-sig", newline="") as stream:
            names = sorted({key(row["skill"]) for row in csv.DictReader(stream)} | set(observed_catalog()))
        version = sha256("\n".join(names).encode()).hexdigest()[:16]
    except (OSError, KeyError, csv.Error):
        version = "no-catalog"
    return "hh-vekha-v1-" + version


def snapshot(db, watch, week, sample, method):
    status, found, total, technologies = sample
    tech = technologies.get(watch["skill_key"])
    count = (tech["count"] if tech else 0) if status == "complete" else None
    di = tech["decay_index"] if tech and tech["valid"] else None
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM watches WHERE id=? AND user_id=?",
                          (watch["id"], watch["user_id"])).fetchone():
            return
        db.execute("""INSERT OR IGNORE INTO weekly_snapshots
                    (watch_id,week,status,method,found,total,count,di) VALUES (?,?,?,?,?,?,?,?)""",
                   (watch["id"], week, status, method, found, total, count, di))


def report_line(watch, current, previous):
    header = f'{watch["skill"]} · {watch["query"]} · {REGIONS.get(watch["area"], watch["area"])}'
    if current["status"] == "unavailable":
        return header + "\nВыборка неполная или источник недоступен. Изменение не рассчитываем."
    if current["status"] == "empty":
        return header + "\nИсточник вернул пустую выдачу. Доля неизвестна."
    share = 100 * current["count"] / current["total"]
    lines = [header, f'{current["count"]} из {current["total"]} вакансий, {share:.1f}%.']
    if previous and previous["status"] == "complete" and previous["total"] and previous["method"] == current["method"]:
        old_share = 100 * previous["count"] / previous["total"]
        lines.append(f'Изменение доли за неделю: {share - old_share:+.1f} п.п.')
        if previous["di"] is not None and current["di"] is not None and previous["di"] != current["di"]:
            lines.append(f'Decay Index: {previous["di"]:.2f} → {current["di"]:.2f}.')
    else:
        lines.append("Первый сопоставимый замер; сравнения пока нет.")
    return "\n".join(lines)


def run(client, now=None):
    if os.getenv("VEKHA_WEEKLY_ENABLED") != "1" or report_mail.mode() != "test":
        raise RuntimeError("Недельный сбор и реальная рассылка не включены.")
    start, end = completed_week(now)
    week, previous_week = start.isoformat(), (start - timedelta(days=7)).isoformat()
    method = method_version()
    db = connect()
    try:
        watches = db.execute("""SELECT w.*, e.address FROM watches w JOIN emails e ON e.user_id=w.user_id
            WHERE e.verified=1 AND NOT EXISTS (
                SELECT 1 FROM weekly_deliveries d WHERE d.user_id=w.user_id AND d.week=? AND d.status='sent'
            ) ORDER BY w.user_id,w.id""", (week,)).fetchall()
        samples, by_user = {}, defaultdict(list)
        for watch in watches:
            existing = db.execute("SELECT 1 FROM weekly_snapshots WHERE watch_id=? AND week=?",
                                  (watch["id"], week)).fetchone()
            if not existing:
                lookup = (watch["query_key"], watch["area"])
                if lookup not in samples:
                    samples[lookup] = collect(client, watch["query"], watch["area"], start, end)
                # Пользователь мог убрать навык во время сбора. Не сохраняем его повторно.
                if db.execute("SELECT 1 FROM watches WHERE id=? AND user_id=?",
                              (watch["id"], watch["user_id"])).fetchone():
                    snapshot(db, watch, week, samples[lookup], method)
            by_user[watch["user_id"]].append(watch)
        sent = 0
        for uid, selected in by_user.items():
            # Один процесс оформляет письмо; повтор тестового запуска использует ту же запись.
            with db:
                db.execute("BEGIN IMMEDIATE")
                address = db.execute("SELECT address FROM emails WHERE user_id=? AND verified=1", (uid,)).fetchone()
                if not address:
                    continue
                delivery = db.execute("SELECT status FROM weekly_deliveries WHERE user_id=? AND week=?",
                                      (uid, week)).fetchone()
                if delivery and delivery["status"] == "sent":
                    continue
                lines = []
                for watch in selected:
                    if not db.execute("SELECT 1 FROM watches WHERE id=? AND user_id=?",
                                      (watch["id"], uid)).fetchone():
                        continue
                    current = db.execute("SELECT * FROM weekly_snapshots WHERE watch_id=? AND week=?",
                                         (watch["id"], week)).fetchone()
                    previous = db.execute("SELECT * FROM weekly_snapshots WHERE watch_id=? AND week=?",
                                          (watch["id"], previous_week)).fetchone()
                    if current:
                        lines.append(report_line(watch, current, previous))
                if not lines:
                    continue
                body = ("Веха · ваши навыки за неделю с " + week + " по " + end.isoformat() +
                        "\n\n" + "\n\n".join(lines) +
                        "\n\nСравниваем только полные выборки открытых вакансий, опубликованных за указанные недели."
                        "\nИзменить список можно в профиле Вехи.")
                try:
                    report_mail.deliver(address["address"], "Веха: недельный отчёт", body, f"weekly-{uid}-{week}")
                except (OSError, RuntimeError):
                    db.execute("INSERT OR REPLACE INTO weekly_deliveries VALUES (?,?,?)", (uid, week, "failed"))
                    continue
                db.execute("INSERT OR REPLACE INTO weekly_deliveries VALUES (?,?,?)", (uid, week, "sent"))
                sent += 1
        return sent
    finally:
        db.close()
