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
from html import unescape
from pathlib import Path
from statistics import mean
from typing import Any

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


def analyse(items: list[dict[str, Any]], vacancies: list[dict[str, Any]]) -> dict[str, Any]:
    catalog = {}
    warning = None
    try:
        with FILE.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                catalog[key(row["skill"])] = row
    except (OSError, KeyError, csv.Error):
        warning = "Таблица индексов SDM недоступна."
    vocabulary = {k: v["skill"] for k,v in catalog.items()}
    vocabulary.update({key(x): x for x in EXTRA})
    vocabulary.update(ALIASES)
    # Short ambiguous names require an explicit skill or their original case in prose.
    terms = sorted(vocabulary, key=len, reverse=True)
    pattern = re.compile(r"(?<![\w+#])(?:" + "|".join(re.escape(t) for t in terms) + r")(?![\w+#])", re.I)
    counts = Counter()
    display = {}
    for raw, vacancy in zip(items, vacancies):
        names = [x.get("name") for x in raw.get("key_skills") or [] if isinstance(x, dict)]
        snippet = raw.get("snippet") or {}
        text = " ".join(str(x or "") for x in (raw.get("name"), raw.get("description"), snippet.get("requirement"), snippet.get("responsibility")))
        for match in pattern.finditer(unescape(re.sub(r"<[^>]*>", " ", text))):
            token = match.group()
            if key(token) in {"r","c","go"} and token != vocabulary[key(token)]:
                continue
            names.append(token)
        skills = set()
        for name in names:
            if isinstance(name,str) and name.strip():
                label = vocabulary.get(key(name), name.strip())
                skills.add(key(label))
                display.setdefault(key(label), label)
        counts.update(skills)
        addr = raw.get("address") or {}
        vacancy.update(latitude=number(addr.get("lat")), longitude=number(addr.get("lng")),
                       address=addr.get("raw") or ", ".join(filter(None,[addr.get("street"),addr.get("building")])),
                       technologies=sorted(display[s] for s in skills))
    technologies = []
    for s,n in counts.most_common():
        row = catalog.get(s,{})
        values = [number(row.get(f)) for f in FIELDS]
        valid = all(v is not None and 0 <= v <= 100 for v in values)
        if valid:
            valid = abs(values[-1]-sum(w*(100-v) for w,v in zip(WEIGHTS,values))) <= .02
        technologies.append(dict(name=display[s], count=n, valid=valid, forecast=row.get("predicted_status"),
                                 growth=number(row.get("momentum_growth_pct")), **dict(zip(FIELDS,values))))
    matched = [t for t in technologies if t["valid"]]
    means = {f: mean(t[f] for t in matched) for f in FIELDS} if len(matched)>=3 else {}
    return dict(means=means, technologies=technologies, matched=len(matched), total=len(counts), warning=warning,
                coverage=100*len(matched)/len(counts) if counts else 0)
