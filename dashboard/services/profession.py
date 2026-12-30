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
from ML.decay_score import score

FILE = Path(__file__).resolve().parents[2] / "ML/data/sdm_indices_2027.csv"
FIELDS = ("adoption_index", "momentum_index", "loyalty_index", "decay_index")
WEIGHTS = (.15, .55, .30)
ALIASES = {"js": "JavaScript", "ts": "TypeScript", "postgres": "PostgreSQL", "postgresql": "PostgreSQL",
           "reactjs": "React", "react.js": "React", "vue.js": "Vue", "nodejs": "Node.js", "golang": "Go",
           "bash": "Bash/Shell (all shells)", "mssql": "Microsoft SQL Server", "html": "HTML/CSS", "css": "HTML/CSS"}
EXTRA = ("Docker", "Kubernetes", "Git", "Linux", "Jenkins", "Terraform", "Kafka", "Ansible", "CI/CD", "AWS")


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


# Состав каталога 2027 фиксирован. Числа могут обновляться отдельно.
CATALOG_KEYS = "9a597bb587e2b175e4a42b78080b290bcf774935a11cc21f13554a6b94e6e2d7"


def read_catalog() -> dict[str, dict[str, str]]:
    """Не используем частично загруженный справочник для подсчёта доли вакансий."""
    result = {}
    with FILE.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            name = key(row.get("skill") or "")
            values = [number(row.get(field)) for field in FIELDS]
            if (not name or name in result or not row.get("category") or None in row
                    or row.get("predicted_status") not in forecast.LABELS
                    or number(row.get("momentum_growth_pct")) is None
                    or any(v is None or not 0 <= v <= 100 for v in values)
                    or abs(values[-1]-sum(w*(100-v) for w,v in zip(WEIGHTS,values))) > .02):
                raise ValueError("Повреждён каталог индексов")
            result[name] = row
    keys = "\n".join(sorted(row["category"]+"\t"+row["skill"] for row in result.values()))
    if sha256(keys.encode()).hexdigest() != CATALOG_KEYS:
        raise ValueError("Изменился состав каталога индексов")
    return result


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
    directions = {}
    try:
        # Идентификаторы платформ в опросе и краткие названия в вакансиях различаются.
        vocabulary, pattern, exact, size = read_vocabulary()
        catalog = {key(vocabulary[key(row["skill"])]): row for row in forecast.current()}
        if len(catalog) != forecast.CATALOG_SIZE:
            raise ValueError("Дублирование технологий v32")
        directions = {(row["category"], row["skill"]): row["status"] for row in catalog.values()}
        model, momentum = forecast.CURRENT_VERSION, forecast.NUMERIC_VERSION
        complete = True
    except (OSError, KeyError, TypeError, csv.Error, ValueError):
        complete = False
        warning = "Выпуск v32 недоступен. "
        try:
            catalog = read_catalog()
        except (OSError, KeyError, ValueError, csv.Error):
            catalog = {}
            warning += "Таблица индексов недоступна."
        if catalog:
            try:
                directions = forecast.directions(catalog)
                warning += "Показан резервный прогноз v25 и индексы CatBoost."
            except (OSError, KeyError, TypeError, csv.Error, ValueError):
                warning += "Модель v25 недоступна. Для направления использован резервный прогноз CatBoost."
        model = forecast.VERSION if directions else "CatBoost" if catalog else None
        momentum = "CatBoost" if catalog else None
        try:
            vocabulary, pattern, exact, size = read_vocabulary()
        except (OSError, KeyError, ValueError, csv.Error):
            warning += " Расширенный словарь недоступен. Частоты могут быть неполными."
            vocabulary = {k: v["skill"] for k,v in catalog.items()}
            vocabulary.update({key(x): x for x in EXTRA})
            vocabulary.update({k: v for k,v in ALIASES.items() if key(v) in catalog})
            pattern = _compile(vocabulary)
            exact = {k: vocabulary[k] for k in ("r", "c", "go") if k in vocabulary}
            size = len(set(vocabulary.values()))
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
        if row and not complete:
            row = dict(row, decay_index=score(row))
        values = [number(row.get(f)) for f in FIELDS]
        valid = bool(row)
        # Направление и числовой прогноз для Momentum проверяются отдельно.
        label = directions.get((row.get("category"), row.get("skill"))) if directions else row.get("predicted_status")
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
                catalog_ready=bool(catalog) and complete, vocabulary_size=size, index_count=len(catalog),
                forecast_model=model, forecast_year=2027, momentum_model=momentum,
                history_year=2026 if history is not None else None,
                coverage=100*len(matched)/len(counts) if counts else 0)
