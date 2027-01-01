# =============================================================================
# Модуль: dashboard/services/profession.py
# Назначение: Сопоставление навыков вакансий и расчёт профиля профессии.
# Входные данные: Вакансии hh.ru и таблица индексов технологий SDM.
# Выходные данные: Частоты навыков, покрытие данных и средние индексы профессии.
# Зависимости: Стандартные библиотеки Python и CSV с индексами SDM.
# Версия: 0.9
# =============================================================================
import csv
import math
import re
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from io import StringIO
from html import unescape
from pathlib import Path
from statistics import mean
from typing import Any

from dashboard.services import forecast

FIELDS = ("adoption_index", "momentum_index", "loyalty_index", "decay_index")


def key(name: str) -> str:
    return " ".join(name.split()).casefold()


def number(value: Any) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


# В выдаче hh.ru начало и конец подсветки могут находиться внутри названия.
_HIGHLIGHT = re.compile(r"</?highlighttext\b[^>]*>", re.I)
_CONTACT = re.compile(
    r"[@<>]|https?[:/]|www\.|(?:\d[\s().+–—-]*){7}|"
    r"\b(?:телефон\w*|тел\.|контакт\w*|пишите|звоните|почт[аеуы]|собака|"
    r"e-?mail|телеграм\w*|telegram|whatsapp|ватсап\w*|тг|tg|skype|скайп)\b|"
    r"\b(?:t|wa)\.me\b|\b(?:[a-z]+:)?//|(?<!\bASP)\.net\b|\w\.(?:ru|рф|com|org|io|me|pro|dev|su|by|kz)\b", re.I
)


_VERSION = re.compile(
    r"(?<![\w#])(Python|C\+\+|С\+\+|Java|PHP|Vue|React|\.NET)\s*(\d{1,2})(?:\.\d+)*(?![\w#])", re.I
)


def _without_version(text: str) -> str:
    # Не принимаем любые цифры за номер версии, например, название компании Python42.
    def replace(match):
        language, version = match.groups()
        token = key(language)
        if token in {"c++", "с++"}:
            allowed = {98, 3, 11, 14, 17, 20, 23, 26}
        else:
            allowed = {"python": {2, 3}, "vue": {2, 3}, "php": {5, 7, 8}, ".net": range(5, 11),
                       "java": range(5, 28), "react": range(15, 20)}[token]
        # Длина строки нужна для верной позиции фрагмента исходной вакансии.
        return language.ljust(len(match.group())) if int(version) in allowed else match.group()
    return _VERSION.sub(replace, text)


def _plain(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = _HIGHLIGHT.sub("", unescape(value))
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", " ", text, flags=re.I | re.S)
    return " ".join(re.sub(r"</?[a-zA-Z][^>]*>", " ", text).split())


def _excerpt(text: str, position: int) -> str | None:
    """Выбираем короткий контекст первого упоминания, пропускаем фрагменты с контактами."""
    if _CONTACT.search(text):
        return None
    if len(text) <= 400:
        return text
    start = min(max(0, position - 120), len(text) - 398)
    end = start + 398
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _ambiguous(text: str, match: re.Match[str]) -> bool:
    token = match.group()
    if token == "C":
        return bool(re.match(r"\s*&\s*B\b|[- ](?:level|suite)\b", text[match.end():], re.I)
                    or re.search(r"\bкатегори[ияю]\s*$", text[:match.start()], re.I))
    if token == "R":
        return bool(re.match(r"\s*&\s*D\b", text[match.end():], re.I))
    if token == "Go":
        return bool(re.match(r"[- ]to[- ]market\b", text[match.end():], re.I)
                    or re.search(r"\b(?:яндекс|yandex)[ .-]+$", text[:match.start()], re.I))
    return False


VOCABULARY = Path(__file__).with_name("technologies.csv")
VOCABULARY_SHA = "2f98cf794042c4635797fd1827f847a1b667690ea2599732f25d2ef5a542a6a4"


def _compile(terms):
    # Сначала длинные сочетания. Например, React Native и React учитываем раздельно.
    groups = {}
    for term in sorted(terms, key=lambda x: (-len(x), x)):
        groups.setdefault(term[0], []).append(re.escape(term[1:]))
    parts = [re.escape(first) + "(?:" + "|".join(rest) + ")" for first, rest in groups.items()]
    return re.compile(r"(?<![\w#])(?:" + "|".join(parts) + r")(?![\w#]|\+\+)", re.I)


@lru_cache(maxsize=2)
def _load_vocabulary(path, modified, size):
    body = path.read_text(encoding="utf-8-sig")
    if sha256(body.encode()).hexdigest() != VOCABULARY_SHA:
        raise ValueError("Повреждён словарь технологий")
    names, prose, exact = {}, set(), {}
    for row in csv.DictReader(StringIO(body), strict=True):
        name, mode = row["name"], row["mode"]
        if mode not in {"case", "tag", "text"} or not name or None in row:
            raise ValueError("Неверная запись технологии")
        for spelling in [name, *filter(None, row["aliases"].split("|"))]:
            token = key(spelling)
            if not token or token in names:
                raise ValueError("Повтор названия технологии")
            names[token] = name
            # Make, Render и другие обычные слова принимаем только из явных тегов.
            if mode != "tag":
                prose.add(token)
            if mode == "case" and (" " not in spelling or spelling == name) and token not in {"golang", "express.js", "expressjs"}:
                exact[token] = spelling
    return names, _compile(prose), exact, len(set(names.values()))


def read_vocabulary():
    stat = VOCABULARY.stat()
    return _load_vocabulary(VOCABULARY, stat.st_mtime_ns, stat.st_size)


def analyse(items: list[dict[str, Any]], vacancies: list[dict[str, Any]], query: str = "") -> dict[str, Any]:
    warning = None
    try:
        vocabulary, pattern, exact, size = read_vocabulary()
    except (OSError, KeyError, TypeError, csv.Error, ValueError):
        warning = "Словарь технологий недоступен. Прогноз временно отключён."
        vocabulary, pattern, exact, size = {}, re.compile(r"(?!)"), {}, 0
    catalog = {}
    if vocabulary:
        try:
            catalog = {key(vocabulary[key(row["skill"])]): row for row in forecast.current()}
            if len(catalog) != forecast.CATALOG_SIZE:
                raise ValueError("Повтор технологий в каталоге")
        except (OSError, KeyError, TypeError, csv.Error, ValueError):
            catalog = {}
            warning = "Прогноз v32+ временно недоступен. Показаны только упоминания навыков."
    complete = bool(catalog)
    model = forecast.CURRENT_VERSION if complete else None
    counts = Counter()
    display = {}
    for raw, vacancy in zip(items, vacancies):
        tags = raw.get("key_skills")
        names = [x.get("name") for x in tags if isinstance(x, dict)] if isinstance(tags, list) else []
        snippet = raw.get("snippet")
        if not isinstance(snippet, dict):
            snippet = {}
        evidence = None
        vacancy.pop("evidence", None)
        for field in ("name", "description", "requirement", "responsibility"):
            is_snippet = field in ("requirement", "responsibility")
            text = _plain((snippet if is_snippet else raw).get(field))
            # Не заменяем кириллический предлог «с» вне явной пары С/С++.
            source = re.sub(r"(?<!\w)С(?=\s*/\s*[CС]\+\+)", "C", text)
            source = _without_version(source)
            position = None
            for match in pattern.finditer(source):
                token = match.group()
                spelling = key(token)
                if spelling not in vocabulary or exact.get(spelling, token) != token:
                    continue
                if spelling in {"r", "c", "go"} and _ambiguous(source, match):
                    continue
                names.append(token)
                if position is None:
                    position = match.start()
            if is_snippet and position is not None and not evidence:
                evidence = _excerpt(text, position)
        if evidence:
            vacancy["evidence"] = evidence
        skills = set()
        for name in names:
            if isinstance(name,str) and name.strip():
                spelling = key(_without_version(name))
                label = vocabulary.get(spelling, name.strip())
                if spelling in {"gitlab ci/cd", "gitlab ci cd"}:
                    skills.add("ci/cd")
                    display.setdefault("ci/cd", "CI/CD")
                skills.add(key(label))
                display.setdefault(key(label), label)
        counts.update(sorted(skills))
        addr = raw.get("address") or {}
        vacancy.update(latitude=number(addr.get("lat")), longitude=number(addr.get("lng")),
                       address=addr.get("raw") or ", ".join(filter(None,[addr.get("street"),addr.get("building")])),
                       technologies=sorted(display[s] for s in skills))
    history = None
    if complete:
        try:
            history = forecast.history()
        except (OSError, KeyError, TypeError, csv.Error, ValueError):
            # Сбой ретроспективы не означает ни ошибку прогноза, ни отсутствие индекса.
            warning = "Проверка за 2026 год временно недоступна."
    technologies = []
    for s,n in counts.most_common():
        row = catalog.get(s,{})
        values = [number(row.get(f)) for f in FIELDS]
        valid = bool(row)
        # Направление и числовой прогноз для Momentum проверяются отдельно.
        label = row.get("status")
        technologies.append(dict(name=display[s], count=n, valid=valid, forecast=label if valid else None,
                                 decline_alert=complete and label == "DECLINING" and row.get("decline_alert") == "1",
                                 experimental=row.get("category") in forecast.EXTENSION,
                                 provider=row.get("category") == "LLM",
                                 backtest=(history or {}).get((row.get("category"), row.get("skill"))),
                                 momentum_status=row.get("predicted_status"),
                                 growth=number(row.get("momentum_growth_pct")), **dict(zip(FIELDS,values))))
    matched = [t for t in technologies if t["valid"]]
    means = {f: mean(t[f] for t in matched) for f in FIELDS} if len(matched)>=3 else {}
    # Не подставляем среднее профессии вместо оценки технологии, в том числе для её синонимов.
    query_skill = vocabulary.get(key(_without_version(query))) if query else None
    return dict(means=means, technologies=technologies, matched=len(matched), total=len(counts), warning=warning,
                query_skill=query_skill,
                catalog_ready=complete, vocabulary_size=size, index_count=len(catalog),
                forecast_model=model, forecast_year=2027, momentum_model=model,
                history_year=2026 if history is not None else None,
                coverage=100*len(matched)/len(counts) if counts else 0)
