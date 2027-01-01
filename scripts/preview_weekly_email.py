"""Generate a demo weekly report without network access unless explicitly asked.

The figures are synthetic, not current job-market data.
"""
import argparse
from datetime import datetime
from dashboard.services import weekly_reports as weekly, report_mail


def example():
    week = int(datetime(2026, 12, 21, tzinfo=weekly.MSK).timestamp())
    rows = [
        {"id": 1, "query_key": "аналитик данных", "area": "1", "query": "Аналитик данных",
         "skill": "SQL", "skill_key": "sql", "last_week": week-weekly.WEEK,
         "last_total": 120, "last_count": 60, "last_index": 49.54},
        {"id": 2, "query_key": "аналитик данных", "area": "1", "query": "Аналитик данных",
         "skill": "Python", "skill_key": "python", "last_week": week-weekly.WEEK,
         "last_total": 120, "last_count": 48, "last_index": 42.0},
    ]
    samples = {("аналитик данных", "1"): {"total": 120, "model": "v32+", "skills": {
        "sql": {"count": 72, "valid": True, "decay_index": 49.54},
        "python": {"count": 45, "valid": True, "decay_index": 42.0},
    }}}
    title, body, _ = weekly.letter(rows, week, samples)
    return "Тест: " + title, "Демонстрационное письмо. Цифры вымышленные.\n\n" + body


def main():
    parser = argparse.ArgumentParser(description="Preview a synthetic weekly Izlom report")
    parser.add_argument("--send-to", metavar="EMAIL", help="Explicitly deliver one demo email to this address")
    args = parser.parse_args()
    title, body = example()
    if args.send_to:
        if not report_mail.enabled() or not report_mail.address(args.send_to):
            parser.error("Настройте SMTP и укажите корректный адрес.")
        report_mail.send(args.send_to, title, body)
        print("Почтовый сервер принял демонстрационное письмо.")
    else:
        print(title + "\n\n" + body)


if __name__ == "__main__":
    main()
