# =============================================================================
# Модуль: scripts/check_decay_weights.py
# Назначение: Сравнение весов Decay Index при одинаковом числовом прогнозе v30.
# Входные данные: Агрегаты опросов прошлых лет, таблицы ML/data и модель v30.
# Выходные данные: Сравнение ROC AUC, средней точности и первых 20 предупреждений.
# Зависимости: requirements-ml.txt, ML.forecast_v30.
# Версия: 1.0
# =============================================================================
"""Контрольный расчёт. Не меняет формулу или выпуск сайта."""
from pathlib import Path
import argparse

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from ML import forecast_v30 as active

base = active.base
extension = active.extension
WEIGHTS = {
    "15/55/30": (.15, .55, .30),
    "12/87/1": (.12, .87, .01),
    "18/82/0": (.18, .82, 0.),
    "equal": (1/3, 1/3, 1/3),
    "0/100/0": (0., 1., 0.),
}


def components(data: pd.DataFrame, waves: pd.DataFrame) -> pd.DataFrame:
    """Ранг до исключения повторов и строк без доступного факта следующего года."""
    year = int(data.target_year.iloc[0])
    rows = data.copy()
    rows["A"] = (100 * rows.groupby("category").adoption.rank(pct=True)).round(2)
    rows["M"] = (50 + 250 * rows.predicted_growth).clip(0, 100).round(2)
    rows["L"] = (rows.loyalty * 100).round(2)
    rows["predicted_growth"] = (100 * rows.predicted_growth).round(2) / 100
    rows = active.evaluation.site_population(extension.eligible(rows))
    checked = base.observed(year, rows, waves)
    checked["obs"] = checked.adoption_next / checked.adoption - 1
    return checked


def index(data: pd.DataFrame, weights: tuple) -> np.ndarray:
    a, m, l = weights
    return (a*(100-data.A) + m*(100-data.M) + l*(100-data.L)).round(2).to_numpy()


def evaluate(year: int, group: str, data: pd.DataFrame) -> list:
    y = data.observed.eq("DECLINING").to_numpy()
    pos, neg = int(y.sum()), int((~y).sum())
    mae = 100 * (data.predicted_growth - data.obs).abs().mean()
    if year == 2026 and group == "site":
        assert round(mae, 4) == 9.3262
    rng = np.random.default_rng(42)
    i = rng.integers(pos, size=(5000, pos, 1))
    j = rng.integers(neg, size=(5000, 1, neg))
    result = []
    for label, weights in WEIGHTS.items():
        s = index(data, weights)
        mat = (s[y, None] > s[~y]) + .5 * (s[y, None] == s[~y])
        assert abs(roc_auc_score(y, s) - mat.mean()) < 1e-12
        # Одни и те же стратифицированные выборки для всех весов данного года.
        sample = np.array([mat[u, v].mean(axis=(1, 2)) for u, v in zip(
            np.split(i, 20), np.split(j, 20))]).ravel()
        if label == "15/55/30":
            ref = sample
        low, high = np.quantile(sample-ref, [.025, .975])
        order = np.argsort(-s, kind="stable")
        result.append(dict(year=year, group=group, n=len(y), declines=pos, mae=mae,
                           weights=label, auc=mat.mean(), ap=average_precision_score(y, s),
                           top20=int(y[order[:20]].sum()), tie20=int(s[order[19]] == s[order[20]]),
                           delta_low=low, delta_high=high))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    waves = pd.read_csv(base.SOURCE / "survey.csv")
    extra = pd.read_csv(extension.SOURCE)
    output = []
    for year in (2024, 2025, 2026):
        primary = components(active.predict(year), waves)
        tools = components(extension.predict(year, extra), extra)
        core = primary[primary.category.ne("Platforms")]
        whole = pd.concat([primary, tools], ignore_index=True)
        for group, section in (("core",core), ("site",primary), ("combined",whole)):
            output.extend(evaluate(year, group, section))
        print(year, len(primary), len(whole), flush=True)
    table = pd.DataFrame(output)
    print(table[table.group.eq("combined")].round(4).to_string(index=False))
    if args.export:
        table.to_csv(args.export, index=False, mode="x", lineterminator="\n")


if __name__ == "__main__":
    main()
