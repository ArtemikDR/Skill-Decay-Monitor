# =============================================================================
# Модуль: scripts/validation_shift.py
# Назначение: Аудит пропусков годовых пар и изменений формы опроса Stack Overflow.
# Входные данные: Семь годовых анкет ML/raw, 2020–2026.
# Выходные данные: Отчёт JSON о сопоставимости волн без сохранения анкет и моделей.
# Зависимости: requirements-ml.txt, ML.survey, scripts.validation_status.
# Версия: 0.9
# =============================================================================
"""Retrospective source diagnostics. Do not feed any diagnostic column to training."""
import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from ML.classification import fit, predict_scores
from ML.status_features import build_dataset
from ML.survey import LABELS, MIN_MENTIONS, parse_skills, read_year, status
from scripts.validation_status import KEYS, OPTIONS, ROOT, observe, predict_year, summarize

# Only spelling or unambiguous product aliases. Composite options keep distinct keys.
NAMES = {
    ("Languages", "Cobol"): "COBOL",
    ("Web", "ASP.NET CORE"): "ASP.NET Core",
    ("Platforms", "Digital Ocean"): "DigitalOcean",
    ("Platforms", "Maven (build tool)"): "Maven",
    ("Platforms", "Pip"): "pip",
    ("Platforms", "IBM Cloud Or Watson"): "IBM Cloud or Watson",
}
SCOPE = {
    ("Platforms", "IBM Cloud Or Watson"): "IBM Cloud",
    ("Platforms", "Docker"): "Docker / Docker Compose",
}
PREFIX = {"Languages": "Language", "Databases": "Database", "Web": "Webframe", "Platforms": "Platform"}
TECH_GATE = {
    "Languages": "I used a programming, scripting, or markup language for any reason",
    "Databases": "I used a database for storage, querying, deployment",
    "Web": "I built, maintained or learned about web technologies",
    "Platforms": "I used a cloud platform or any tools related to cloud technologies",
}


def alias(category: str, skill: str) -> str:
    return NAMES.get((category, skill), skill)


def normalize(wave: dict) -> dict:
    result = {}
    for (category, skill), rec in wave.items():
        name = alias(category, skill)
        if (category, name) in result:
            raise ValueError(f"Two aliases in the same survey: {category}/{name}")
        result[category, name] = {**rec, "skill": name}
    return result


def inspect_form(path: Path, columns: dict, expected_rows: int) -> dict:
    """Read only fixed technology columns and count exact tokens in free-entry answers."""
    available = set(pd.read_csv(path, nrows=0).columns)
    routing = {v + "Choice" for v in PREFIX.values()} | {"TechDropDown", "ToolsTechHaveWorkedWith"}
    fields = {v[0] for v in columns.values()} | (routing & available)
    entry = {cat: ("Languages" if cat == "Languages" else prefix) + "HaveEntry"
             for cat, prefix in PREFIX.items()}
    fields.update(set(entry.values()) & available)
    for name in ("valid_response", "ValidResponse", "validResponse"):
        if name in available:
            fields.add(name)
    data = pd.read_csv(path, usecols=sorted(fields), dtype=str, keep_default_na=False)
    for name in ("valid_response", "ValidResponse", "validResponse"):
        if name in data:
            data = data[data[name].str.strip().str.lower().isin(["1", "true", "yes"])]
            break
    if len(data) != expected_rows:
        raise ValueError("Survey filters or parser differ")
    info = {}
    for cat, (field, _) in columns.items():
        answer = data[field].map(lambda value: parse_skills(value) is not None)
        choice = PREFIX[cat] + "Choice"
        result = {"field": field, "answers": int(answer.sum()), "rows": len(data)}
        if choice in data or "TechDropDown" in data:
            if choice in data:
                yes = data[choice].eq("Yes")
            else:
                choice = "TechDropDown"
                yes = data[choice].map(lambda s: TECH_GATE[cat] in s.split(";"))
            result.update(gate=choice, yes=int(yes.sum()), yes_without_answer=int((yes & ~answer).sum()),
                          answer_without_yes=int((answer & ~yes).sum()))
        if entry[cat] in data:
            # Do not publish free text. Report only matches to previously known keys.
            result["_entry"] = Counter(token for value in data[entry[cat]]
                                       for token in {k.strip().casefold() for k in value.split(";") if k.strip()})
        info[cat] = result
    if "ToolsTechHaveWorkedWith" in data:
        info["Platforms"]["_tools"] = set().union(*(parse_skills(s) or set()
                                                   for s in data.ToolsTechHaveWorkedWith.unique()))
    return info


def breakdown(category: str, source: dict, future: dict, form: dict, next_form: dict) -> dict:
    """Diagnostic joins only. No classification decision may depend on the target wave."""
    old = {name: v for (cat, name), v in source.items() if cat == category and v["mentions"] >= MIN_MENTIONS}
    new = {name: v for (cat, name), v in future.items() if cat == category and v["mentions"] >= MIN_MENTIONS}
    common = sorted(old.keys() & new.keys())
    if not common:
        raise ValueError(f"No common technologies for {category}")
    lost = sorted(old.keys() - new.keys())
    added = sorted(new.keys() - old.keys())
    by_alias = {alias(category, skill): skill for skill in new}
    changes = {}
    for name in lost:
        replacement = by_alias.get(alias(category, name))
        if (category, name) in future:
            reason = "low_count"
        elif replacement:
            reason = "alias"
        elif SCOPE.get((category, name)) in new:
            reason = "scope_changed"
            replacement = SCOPE[category, name]
        else:
            reason = "absent"
        changes[name] = {"reason": reason, "new_name": replacement,
                         "exact_write_ins": next_form.get("_entry", {}).get(name.casefold())}
        if "_entry" in next_form and changes[name]["exact_write_ins"] is None:
            changes[name]["exact_write_ins"] = 0
    growth = [new[name]["adoption"] / old[name]["adoption"] - 1 for name in common]
    return {
        "source_n": len(old), "target_n": len(new), "matched": len(common),
        "reasons": dict(Counter(item["reason"] for item in changes.values())), "lost": changes,
        "added": added, "from_previous_tools": sorted(set(added) & form.get("_tools", set())),
        "median_share_lost": median(old[s]["adoption"] for s in lost) if lost else None,
        "median_share_retained": median(old[s]["adoption"] for s in common),
        "classes": dict(Counter(map(status, growth))), "median_growth": median(growth),
        "mentions_per_answer_common": [sum(wave[s]["adoption"] for s in common) for wave in (old, new)],
        "mentions_per_answer_all": [sum(info["adoption"] for info in wave.values()) for wave in (old, new)],
    }


def compare(waves: dict, year: int) -> dict:
    """Normalize training names only in the past. Preserve original test keys and labels."""
    past = {y: wave for y, wave in waves.items() if y < year}
    original = predict_year(past, year)
    corrected = predict_year({y: normalize(wave) for y, wave in past.items()}, year)
    names = {(cat, alias(cat, raw)): raw for cat, raw in past[year - 1]}
    corrected["skill"] = [names[cat, canonical] for cat, canonical in corrected[KEYS].itertuples(index=False)]
    joined = original.merge(corrected[KEYS + ["blend"]].rename(columns={"blend": "alias_blend"}),
                            on=KEYS, how="outer", validate="one_to_one")
    if joined[["blend", "alias_blend"]].isna().any().any():
        raise ValueError("Source keys changed")
    scored, coverage = observe(joined, waves[year])
    before = scored.blend.eq(scored.actual_status)
    after = scored.alias_blend.eq(scored.actual_status)
    return {
        "matched": coverage["matched"], "changed": int(scored.blend.ne(scored.alias_blend).sum()),
        "repaired": int((after & ~before).sum()), "new_errors": int((before & ~after).sum()),
        "methods": summarize(scored, ["blend", "alias_blend"]),
    }


def fixed_rows(reference: pd.DataFrame, normalized: pd.DataFrame) -> pd.DataFrame:
    """Restore original training keys, order and targets. Only history features may differ."""
    keys = ["source_year", *KEYS]
    query = reference[keys].copy()
    query["skill"] = [alias(c, s) for c, s in query[KEYS].itertuples(index=False)]
    selected = query.merge(normalized, on=keys, how="left", sort=False, validate="one_to_one", indicator=True)
    if not selected._merge.eq("both").all():
        raise ValueError("Normalization dropped a historical observation")
    selected["skill"] = reference.skill.to_numpy()
    for col in ["actual_status", "target_year", "actual_growth", "adoption"]:
        if col in reference and not np.array_equal(reference[col].to_numpy(), selected[col].to_numpy()):
            raise ValueError(f"Unexpected change in {col}")
    return selected[reference.columns]


def history_control(waves: dict, year: int) -> dict:
    past = {y: wave for y, wave in waves.items() if y < year}
    train, inputs, _ = build_dataset(past)
    aligned, current, _ = build_dataset({y: normalize(wave) for y, wave in past.items()})
    fixed_train, fixed_inputs = fixed_rows(train, aligned), fixed_rows(inputs, current)
    issued = inputs[KEYS + ["adoption"]].copy()
    for label, rows, test in [("control", train, inputs), ("history", fixed_train, fixed_inputs)]:
        scores = []
        for option in OPTIONS:
            model, _ = fit(option, rows)
            scores.append(predict_scores(option, model, test))
        issued[label] = np.asarray(LABELS)[np.mean(scores, axis=0).argmax(axis=1)]
    scored, coverage = observe(issued, waves[year])
    return {"matched": coverage["matched"], "train": len(train), "extra_rows_in_full_normalization": len(aligned) - len(train),
            "changed": int(scored.control.ne(scored.history).sum()), "methods": summarize(scored, ["control", "history"])}


def run(raw: Path) -> dict:
    waves, forms = {}, {}
    report = {"sha256": {}, "forms": {}, "diagnostics": {}, "comparison": {}}
    for year in range(2020, 2027):
        waves[year], source = read_year(raw, year)
        report["sha256"][year] = source["sha256"]
        if year >= 2023:
            info = inspect_form(Path(source["file"]), source["columns"], source["rows"])
            for cat in PREFIX:
                if info[cat]["answers"] != source["answered"][cat]:
                    raise ValueError(f"Answer denominator mismatch: {year}, {cat}")
            forms[year] = info
            report["forms"][year] = {
                cat: {k: v for k, v in rec.items() if not k.startswith("_")} for cat, rec in info.items()
            }
    for year in range(2024, 2027):
        report["diagnostics"][year] = {
            cat: breakdown(cat, waves[year - 1], waves[year], forms[year - 1][cat], forms[year][cat])
            for cat in PREFIX
        }
        report["comparison"][year] = compare(waves, year)
        report["comparison"][year]["history_control"] = history_control(waves, year)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT / "raw")
    args = parser.parse_args()
    print(json.dumps(run(args.raw), ensure_ascii=True, indent=2, allow_nan=False))
