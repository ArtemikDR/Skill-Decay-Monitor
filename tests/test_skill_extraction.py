# =============================================================================
# Модуль: tests/test_skill_extraction.py
# Назначение: Проверка извлечения технологий и коротких фрагментов объявлений.
# Входные данные: Примеры из hh_vacancies_cleaned.csv и тестовые ответы поиска.
# Выходные данные: Проверки состава навыков, источника и длины фрагментов.
# Зависимости: pytest, dashboard.app и dashboard.services.profession.
# Версия: 0.9
# =============================================================================

from typing import Any

import pytest

from dashboard import app as web
from dashboard.services.profession import analyse


def vacancy(**raw: Any) -> dict[str, Any]:
    row = {}
    analyse([raw], [row])
    return row


@pytest.mark.parametrize("text,expected", [
    ("C&B- партнёр ИТ", []),
    ("Знание С/С++.", ["C", "C++"]),
    ("Oracle developer (+Vue+C#)", ["C#", "Oracle", "Vue"]),
    ("Администрирование серверов баз данных Postgre SQL, My SQL.", ["MySQL", "PostgreSQL"]),
    ("C developer / С разработчик", ["C"]),
    ("Техлидерство: Java/Go", ["Go", "Java"]),
    ("Go-to-market, C-level, R & D, водитель категории C", []),
    ("Опыт c 1С и 1C, Pythons, go to market", ["1С:Предприятие"]),
    ("Pythons, go to market, категория C", []),
    ("Работа с С# и C++, программирование на R", ["C#", "C++", "R"]),
    ("Python+Django, SQL, JS, JavaScript", ["Django", "JavaScript", "Python", "SQL"]),
])
def test_ambiguous_names_and_separators(text, expected):
    assert vacancy(name=text)["technologies"] == expected


def test_explicit_tag_has_priority_over_case_filter():
    assert vacancy(key_skills=[{"name":"go"}, {"name":"Golang"}])["technologies"] == ["Go"]


def test_highlighting_cannot_turn_csharp_into_c_or_split_postgres():
    row = vacancy(snippet={
        "requirement":"<p>Знание <highlighttext>C</highlighttext># и Post<highlighttext>gre</highlighttext>SQL.</p>",
        "responsibility":"Программировать на Python.",
    })
    assert row["technologies"] == ["C#", "PostgreSQL", "Python"]
    assert row["evidence"] == "Знание C# и PostgreSQL."


def test_fragments_are_not_joined_to_invent_composite_skills():
    row = vacancy(name="Spring", description="Boot", snippet={"requirement":"Опыт работы"})
    # Spring теперь есть в словаре как отдельный фреймворк. Склеивать поля в Spring Boot нельзя.
    assert row["technologies"] == ["Spring"] and "evidence" not in row
    assert "Spring Boot" not in row["technologies"]
    assert vacancy(name="Spring Boot")["technologies"] == ["Spring Boot"]


def test_description_and_title_are_never_returned_as_evidence():
    row = vacancy(name="Python", description="Работа с Git", snippet={"requirement":"Опыт работы."})
    assert row["technologies"] == ["Git", "Python"] and "evidence" not in row


@pytest.mark.parametrize("value", [None, "Python", ["Python"], 5])
def test_non_mapping_snippet(value):
    row = vacancy(name="Python", snippet=value)
    assert row["technologies"] == ["Python"] and "evidence" not in row


@pytest.mark.parametrize("contact", [
    "name&#64;example.test", "t.me/person", "https://example.test/abc",
    "+7 (999) 123-45-67", "@recruiter", "почта example", "telegram: recruiter",
])
def test_skip_whole_contact_fragment_before_clipping(contact):
    row = vacancy(snippet={"requirement":"Python " + "текст " * 85 + contact,
                           "responsibility":"Поддержка сервиса на ASP.NET Core"})
    assert row["evidence"] == "Поддержка сервиса на ASP.NET Core"


def test_long_snippet_keeps_mention_without_html():
    text = "работа " * 90 + "&lt;highlighttext&gt;Django&lt;/highlighttext&gt;" + " задачи" * 100
    row = vacancy(snippet={"responsibility":text})
    assert len(row["evidence"]) <= 400
    assert "Django" in row["evidence"] and "<" not in row["evidence"]


def test_api_serves_plain_snippet_per_vacancy(monkeypatch):
    items = [{"name":"Аналитик", "snippet":{"requirement":"Знание <highlighttext>SQL</highlighttext>"}},
             {"name":"Python", "snippet":{"responsibility":"Python, пишите @example"}}]
    monkeypatch.setattr(web.client, "search_vacancies", lambda *_: dict(items=items, found=len(items)))
    rows = web.app.test_client().get("/api/vacancies?q=Python").json["vacancies"]
    assert rows[0]["evidence"] == "Знание SQL"
    assert "evidence" not in rows[1]
