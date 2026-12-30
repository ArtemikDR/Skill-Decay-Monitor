# =============================================================================
# Модуль: scripts/study_sample.py
# Назначение: Локальная проверка симулятора в браузере без обращений к hh.ru.
# Входные данные: Архив проекта при наличии или изолированный тестовый пример.
# Выходные данные: Ответ тестового клиента Flask без контактов, названий компаний и адресов.
# Зависимости: csv, json, dashboard.app, unittest.mock.
# Версия: 0.9
# =============================================================================
import csv
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from dashboard.app import app, client

SOURCE = Path(__file__).resolve().parents[1] / "data/Initial data/hh_vacancies_cleaned.csv"


def sample() -> list[dict]:
    if SOURCE.exists():
        with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
            return [
                {"id": str(i), "name": row["job_title"], "experience": {"name": row["experience"] or "Не указан"},
                 "snippet": {"requirement": row["skills"], "responsibility": row["description"]}}
                for i, row in enumerate(csv.DictReader(stream))
            ]
    # Только регрессионный тест чистой установки. Не подмешивается в выдачу сайта.
    return [
        {"id": str(i), "name": f"Тест {i}", "experience": {"name": "3-6" if i else "1-3"},
         "snippet": {"requirement": tags}}
        for i, tags in enumerate(["Git", "SQL Python", "SQL PostgreSQL", "Python Java", ""])
    ]


def main() -> None:
    items = sample()
    with patch.object(client, "search_vacancies", return_value={"items": items, "found": len(items)}):
        with redirect_stdout(sys.stderr):
            reply = app.test_client().get("/api/vacancies", query_string={"q": "Архив", "area": "113"})
    if reply.status_code != 200:
        raise RuntimeError(reply.status)
    result = reply.get_json()
    for i, row in enumerate(result["vacancies"]):
        row["Должность"] = f"Досье {i}"
        row.pop("evidence", None)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
