# =============================================================================
# Модуль: scripts/build_survey_extension.py
# Назначение: Сверка таблиц v30 и v31 с исходными годовыми анкетами Stack Overflow.
# Входные данные: ML/raw/2021.txt … 2026.txt, исходный состав ML/data/v25/survey.csv.
# Выходные данные: Обезличенные агрегаты по технологиям. Существующие файлы сохраняются.
# Зависимости: requirements-ml.txt, ML.survey, ML.forecast_v25.
# Версия: 1.0
# =============================================================================
"""По умолчанию сравнить агрегаты, при --export-dir записать в пустую папку."""

import argparse
import csv
from collections import Counter
from io import StringIO
import math
from pathlib import Path

import pandas as pd

from ML import survey, forecast_v25 as base

FIELDS = ("source_year", "category", "skill", "adoption", "wanted", "loyalty",
          "new_interest", "log_mentions", "log_answered")
EDITORS = {2021: "NEWCollabTools", 2022: "NEWCollabTools", 2023: "NEWCollabTools",
           2024: "NEWCollabTools", 2025: "DevEnvs", 2026: "DevIDE"}
ADDITIONAL = ("CodeTest", "KnowMgmt", "EntSearch", "SecOps")
ALIASES = {"IntelliJ": "IntelliJ IDEA", "PHPStorm": "PhpStorm", "Webstorm": "WebStorm",
           "Netbeans": "NetBeans", "Goland": "GoLand",
           "Rad Studio (Delphi, C++ Builder)": "RAD Studio (Delphi, C++ Builder)"}
EXCLUDED = {2023: {"condo"}, 2025: {"Claude Code", "Aider", "Cline and/or Roo", "Lovable.dev", "Bolt"}}


def read_extra(raw: Path, year: int, prefixes: dict[str, str]) -> list[tuple]:
    """Имена колонок передаём явно. Не объединяем вопросы о шести месяцах и о годе."""
    csv.field_size_limit(10_000_000)
    groups = {name: [Counter() for _ in range(5)] for name in prefixes}
    with survey.find_file(raw, year).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader)
        valid = next((header.index(col) for col in ("valid_response", "ValidResponse", "validResponse")
                      if col in header), None)
        positions = {key: (header.index(prefix+"HaveWorkedWith"), header.index(prefix+"WantToWorkWith"))
                     for key,prefix in prefixes.items()}
        for row in reader:
            if not row or (valid is not None and row[valid].strip().lower() not in ("1","true","yes")):
                continue
            for key, (have, want) in positions.items():
                current = survey.parse_skills(row[have])
                if current is None:
                    continue
                total, used, desired, paired, loyal = groups[key]
                current = {ALIASES.get(item, item) for item in current}
                total["all"] += 1
                used.update(current)
                plans = survey.parse_skills(row[want])
                if plans is None:
                    continue
                plans = {ALIASES.get(item, item) for item in plans}
                total["both"] += 1
                paired.update(current)
                desired.update(plans)
                loyal.update(current & plans)
    result = []
    for key, (total, used, desired, paired, loyal) in groups.items():
        for name, count in sorted(used.items()):
            users = paired[name]
            others = total["both"] - users
            if min(count, users, others) < survey.MIN_MENTIONS:
                continue
            if key == "IDE" and name in EXCLUDED.get(year,set()):
                continue
            result.append((year, key, name, count/total["all"], desired[name]/total["both"],
                           loyal[name]/users, (desired[name]-loyal[name])/others,
                           math.log1p(count), math.log1p(total["all"])))
    return result


def build(raw: Path) -> dict[str, str]:
    known = pd.read_csv(base.SOURCE / "survey.csv")
    retained, extra = [], []
    providers = read_extra(raw, 2026, {"LLM": "LLM"})
    for year, editor in EDITORS.items():
        groups = {"IDE": editor}
        if year == 2026:
            groups.update({key:key for key in ADDITIONAL})
        extra.extend(read_extra(raw, year, groups))
        if year >= 2022:
            records, _ = survey.read_year(raw, year)
            for item in known.loc[known.source_year.eq(year)].itertuples():
                raw_row = records[item.category, item.skill]
                count = raw_row["loyalty_n"] * raw_row["loyalty"]
                if (not math.isclose(count, round(count), abs_tol=1e-9, rel_tol=0)
                        or raw_row["answered"] != round(math.expm1(item.log_answered))
                        or raw_row["mentions"] != round(math.expm1(item.log_mentions))
                        or not math.isclose(raw_row["loyalty"], item.loyalty, abs_tol=1e-12)):
                    raise ValueError(f"{year} — расходятся данные по {item.skill}")
                retained.append((year, item.category, item.skill, round(count), raw_row["answered"]))
        print(year, "проверено", flush=True)
    data = {}
    for filename, headers, rows in (("v30_extra.csv", FIELDS, extra),
                                    ("v31_llm.csv", FIELDS, providers),
                                    ("v30_retained.csv", base.KEYS + ["loyal","answered"], retained)):
        s = StringIO()
        writer = csv.writer(s, lineterminator="\n")
        writer.writerow(headers)
        writer.writerows(rows)
        data[filename] = s.getvalue()
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=base.DATA.parent / "raw")
    parser.add_argument("--export-dir", type=Path)
    args = parser.parse_args()
    for name, content in build(args.raw).items():
        if args.export_dir:
            args.export_dir.mkdir(parents=True, exist_ok=True)
            with (args.export_dir / name).open("x", encoding="utf-8", newline="") as stream:
                stream.write(content)
        elif (base.DATA / name).read_text(encoding="utf-8-sig") != content:
            raise ValueError(f"Исходные агрегаты {name} не совпадают с анкетами")
        print(name, len(content.splitlines()) - 1)


if __name__ == "__main__":
    main()
