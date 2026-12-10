# =============================================================================
# Модуль: scripts/study_vacancies.py
# Назначение: Исследует архив вакансий и сопоставляет динамику спроса с зарплатными данными.
# Входные данные: Путь к ZIP-архиву вакансий, передаваемый при запуске скрипта.
# Выходные данные: Сводный файл data/results/vacancy_evidence.json.
# Зависимости: pandas и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

"""Исследование архивных вакансий. Запуск: python scripts/study_vacancies.py ПУТЬ_К_ZIP"""
import argparse
import ast
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
START = pd.Timestamp("2023-11-01")
END = pd.Timestamp("2024-05-01")
WEIGHTS = (0, .25, .5, .75, 1)


def read_archive(path):
    frame = pd.read_csv(path, low_memory=False)
    frame = frame.loc[(frame.country_name == "Россия") & (frame.data_source == "hh")].copy()
    frame["date"] = pd.to_datetime(frame.last_found_at, format="%m/%d/%Y %I:%M:%S %p")
    frame = frame.sort_values("date").drop_duplicates("id", keep="last")
    frame = frame.loc[(frame.date >= START) & (frame.date < END)].copy()
    frame["tags"] = frame.raw_skills.apply(lambda text: sorted({s.strip().casefold() for s in ast.literal_eval(text) if s.strip()}))
    bounds = frame[["salary_from", "salary_to"]]
    frame["pay"] = bounds.where(bounds > 0).mean(axis=1)
    return frame


def aggregate(frame):
    tagged = frame.loc[frame.tags.str.len() > 0]
    typical = tagged.pay.median()
    output = {}
    for tag, group in tagged.explode("tags").groupby("tags"):
        median = group.pay.median() if group.pay.count() else None
        output[tag] = dict(count=len(group), total=len(tagged), share=len(group)/len(tagged),
                           paid=int(group.pay.count()), median=median,
                           relative=median/typical if median is not None else None)
    return output


def compare(early, late, min_paid=5):
    for tag in sorted(early.keys() & late.keys()):
        a, b = early[tag], late[tag]
        if min(a["count"], b["count"]) < 10 or min(a["paid"], b["paid"]) < min_paid:
            continue
        demand = math.log(b["share"]/a["share"])
        pay = math.log(b["relative"]/a["relative"])
        error = math.sqrt(1/a["count"] - 1/a["total"] + 1/b["count"] - 1/b["total"])
        yield tag, demand, pay, error


def evaluate(months):
    results = []
    for j in range(2,len(months)):
        previous, current, future = months[j-2:j+1]
        pairs = []
        for tag, demand, pay, _ in compare(previous, current):
            # Include disappearance if a tag is absent in the following month.
            observed = future.get(tag, {}).get("share", 0)/current[tag]["share"] - 1
            pairs.append((demand,pay,observed))
        for weight in WEIGHTS:
            if not pairs:
                continue
            predictions = [math.expm1(weight*d + (1-weight)*p) for d,p,_ in pairs]
            errors = [abs(pred-y) for pred,(_,_,y) in zip(predictions,pairs)]
            flat_errors = [abs(y) for _,_,y in pairs]
            results.append(dict(month=str(pd.Period(START, freq="M")+j), n=len(pairs),
                                demand_weight=weight, mae_pct=100*sum(errors)/len(errors),
                                flat_mae_pct=100*sum(flat_errors)/len(pairs)))
    return pd.DataFrame(results)


def direction(change, demand, error):
    if change > math.log(1.10) and demand - 1.96*error > 0:
        return "Рост"
    if change < -math.log(1.10) and demand + 1.96*error < 0:
        return "Снижение"
    return "Нет ясного направления"


def build(path):
    frame = read_archive(path)
    periods = [aggregate(chunk) for _,chunk in frame.groupby(frame.date.dt.to_period("M"))]
    trial = evaluate(periods)
    split = pd.Timestamp("2024-02-01")
    a, b = aggregate(frame[frame.date < split]), aggregate(frame[frame.date >= split])
    unique = frame.assign(half=frame.date >= split).drop_duplicates(["half", "employer_id", "name", "region_id"])
    unique_signals = {tag: (d, p, e) for tag, d, p, e in compare(
        aggregate(unique[~unique.half]), aggregate(unique[unique.half]))}
    rows = []
    # Descriptive emphasis on observed demand. The one-month validation is reported separately.
    for tag, demand, pay, error in compare(a,b):
        change = .75*demand + .25*pay
        status = direction(change, demand, error)
        check = unique_signals.get(tag)
        repeat_note = "Не хватает наблюдений для проверки повторов."
        if check is not None:
            dedup_demand, dedup_pay, dedup_error = check
            robust = direction(.75*dedup_demand + .25*dedup_pay, dedup_demand, dedup_error)
            repeat_note = "После объединения одинаковых должностей одного работодателя в регионе: " + robust.lower() + "."
        rows.append(dict(skill=tag, early=a[tag], late=b[tag], status=status, repeat_note=repeat_note,
                         demand_pct=round(math.expm1(demand)*100,1), pay_pct=round(math.expm1(pay)*100,1),
                         index=round(1/(1+math.exp(change)),3)))
    return {"records":len(frame),"tagged":int((frame.tags.str.len()>0).sum()),
            "paid":int(frame.pay.notna().sum()),"skills":rows}, trial


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    catalog, trial = build(args.archive)
    (ROOT/"data/results/vacancy_evidence.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print({k:v for k,v in catalog.items() if k!="skills"})
    print(pd.Series([r["status"] for r in catalog["skills"]]).value_counts())
    print(trial.round(2).to_string(index=False))
