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
OBSERVED_FILES = (FILE.with_name("vekha_ide_observed_2026.csv"), FILE.with_name("vekha_cloud_observed_2026.csv"))
FIELDS = ("adoption_index", "momentum_index", "loyalty_index", "decay_index")
WEIGHTS = (.15, .55, .30)
ALIASES = {"js": "JavaScript", "ts": "TypeScript", "postgres": "PostgreSQL", "postgresql": "PostgreSQL",
           "reactjs": "React", "react.js": "React", "vue.js": "Vue", "nodejs": "Node.js", "golang": "Go",
           "bash": "Bash/Shell (all shells)", "mssql": "Microsoft SQL Server", "html": "HTML/CSS", "css": "HTML/CSS"}
OBSERVED_ALIASES = {"aws": "Amazon Web Services (AWS)", "amazon web services": "Amazon Web Services (AWS)", "azure": "Microsoft Azure", "gcp": "Google Cloud", "google cloud platform": "Google Cloud", "vscode": "Visual Studio Code", "vs code": "Visual Studio Code", "jupyter notebook": "Jupyter Notebook/JupyterLab", "jupyterlab": "Jupyter Notebook/JupyterLab"}
EXTRA = ("Docker", "Kubernetes", "Git", "Linux", "Jenkins", "Terraform", "Kafka", "Ansible", "CI/CD", "AWS")


def key(name: str) -> str:
    return " ".join(name.split()).casefold()


def number(value: Any) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def observed_catalog():
    observations = {}
    for path in OBSERVED_FILES:
        try:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    observations.setdefault(key(row["skill"]), row)
        except (OSError, KeyError, csv.Error):
            continue
    return observations


def analyse(items: list[dict[str, Any]], vacancies: list[dict[str, Any]]) -> dict[str, Any]:
    catalog = {}
    warning = None
    try:
        with FILE.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                catalog[key(row["skill"])] = row
    except (OSError, KeyError, csv.Error):
        warning = "Таблица индексов SDM недоступна."
    observed = observed_catalog()
    vocabulary = {k: v["skill"] for k,v in catalog.items()}
    vocabulary.update({k: v["skill"] for k, v in observed.items() if k not in vocabulary})
    vocabulary.update({key(x): x for x in EXTRA})
    vocabulary.update(ALIASES)
    vocabulary.update({alias: target for alias,target in OBSERVED_ALIASES.items() if key(target) in observed})
    # Short ambiguous names require an explicit skill or their original case in prose.
    terms = sorted(vocabulary, key=lambda value: (-len(value), value))
    pattern = re.compile(r"(?<![\w+#])(?:" + "|".join(re.escape(t) for t in terms) + r")(?![\w+#])", re.I)
    counts = Counter()
    display = {}
    for raw, vacancy in zip(items, vacancies):
        names = [x.get("name") for x in raw.get("key_skills") or [] if isinstance(x, dict)]
        evidence = {}
        for name in names:
            if isinstance(name, str) and name.strip():
                evidence[key(vocabulary.get(key(name), name.strip()))] = "Указано в ключевых навыках работодателя."
        snippet = raw.get("snippet") or {}
        text = " ".join(str(x or "") for x in (raw.get("name"), raw.get("description"), snippet.get("requirement"), snippet.get("responsibility")))
        text = unescape(re.sub(r"<[^>]*>", " ", text))
        for match in pattern.finditer(text):
            token = match.group()
            fragment = text[max(0, match.start()-48):min(len(text), match.end()+48)].strip()
            if key(token) in {"r","c","go"}:
                if token != vocabulary[key(token)]:
                    continue
                # Одиночные буквы и английский глагол без контекста не считаем технологиями.
                if not re.search(r"программ|разработ|backend|developer|language|язык|аналит|data|стек|\bAPI\b|\bC\+\+\b|\bPython\b", fragment, re.I):
                    continue
            if key(token) in {"cursor", "nano", "rider", "windsurf", "trae", "zed", "eclipse", "vim"}:
                if not re.search(r"\bIDE\b|редактор|сред[аеуы] разработ|code editor|developer tools|инструмент|\bDevTools\b|\bPyCharm\b|\bVisual Studio\b", fragment, re.I):
                    continue
            if key(token) in {"make", "cargo", "composer", "bun", "ninja", "poetry", "apt", "railway", "yarn", "pacman", "pip"}:
                if not re.search(r"пакет|package manager|build tool|сборк|\bCI/CD\b|\bDevOps\b|\bRust\b|\bPython\b|\bPHP\b|\bNode.js\b|\bJavaScript\b|\bLinux\b|\bwebpack\b", fragment, re.I):
                    continue
            names.append(token)
            evidence.setdefault(key(vocabulary[key(token)]), fragment)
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
                       technologies=sorted(display[s] for s in skills),
                       evidence={display[s]: evidence[s] for s in skills if s in evidence})
    technologies = []
    for s,n in counts.most_common():
        row = catalog.get(s,{})
        values = [number(row.get(f)) for f in FIELDS]
        valid = all(v is not None and 0 <= v <= 100 for v in values)
        if valid:
            valid = abs(values[-1]-sum(w*(100-v) for w,v in zip(WEIGHTS,values))) <= .02
        observation = observed.get(s)
        observation = ({name:number(observation.get(name)) for name in
                        ("mentions","answered","loyalty_n","adoption_share_pct","loyalty_pct","survey_year","previous_share_pct","previous_answered","observed_change_pp")}
                       if observation else None)
        technologies.append(dict(name=display[s], count=n, valid=valid, observed=observation, forecast=row.get("predicted_status"),
                                 growth=number(row.get("momentum_growth_pct")), **dict(zip(FIELDS,values))))
    matched = [t for t in technologies if t["valid"]]
    means = {f: mean(t[f] for t in matched) for f in FIELDS} if len(matched)>=3 else {}
    return dict(means=means, technologies=technologies, matched=len(matched), total=len(counts), warning=warning,
                coverage=100*len(matched)/len(counts) if counts else 0,
                indexed_catalog=len(catalog), observed_catalog=len(observed))
