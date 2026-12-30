# =============================================================================
# Модуль: scripts/validate_core.py
# Назначение: Сравнение весов индекса и направлений v32 на одинаковых наблюдениях.
# Входные данные: Исторические опросы и данные модели. Необязательный кэш прогнозов.
# Выходные данные: Качество на последующих годах и сравнение с исходной формулой.
# Зависимости: requirements-ml.txt, ML.forecast_v32.
# Версия: 1.0
# =============================================================================
"""Проверка формулы. Ничего не меняет в рабочем выпуске."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from ML import forecast_v32 as model

base = model.base
YEARS = (2024, 2025, 2026)
CURRENT = (15, 55, 30)


def panel(cache: Path | None = None) -> pd.DataFrame:
    raw = pd.read_csv(base.SOURCE / "survey.csv")
    extra = pd.read_csv(model.extension.SOURCE)
    waves = pd.concat([raw, extra], ignore_index=True)
    # Ранг в вопросе до исключения повторов и строк с пропуском в следующей волне.
    waves["A"] = (100 * waves.groupby(["category","source_year"]).adoption.rank(pct=True)).round(2)
    waves["L"] = (100 * waves.loyalty).round(2)
    groups = []
    for year in YEARS:
        if cache:
            core = pd.read_csv(cache / f"v31_main_{year}.csv", float_precision="round_trip")
            tools = pd.read_csv(cache / f"v31_ext_{year}.csv", float_precision="round_trip")
        else:
            core = model.previous.previous.predict(year)
            tools = model.extension.predict(year, extra)
        issued = pd.concat([core, tools], ignore_index=True).copy()
        issued["M"] = (50 + 250 * issued.predicted_growth).clip(0,100).round(2)
        data = model.audit(year, core, tools, extra, raw)
        data = data.merge(issued[base.KEYS+["M"]], on=base.KEYS, validate="1:1")
        data = data.merge(waves[base.KEYS+["A","L"]], on=base.KEYS, validate="1:1")
        if len(data) != {2024:167,2025:117,2026:153}[year] or data[["A","L","M"]].isna().any().any():
            raise ValueError("Разные технологии или неполные показатели")
        groups.append(data)
    if model.previous.retrospective(groups[-1]) != model.CHECK.read_text(encoding="utf-8-sig"):
        raise ValueError("Разошлась проверка 2026 года")
    result = pd.concat(groups, ignore_index=True)
    result["DI"] = (.15*(100-result.A) + .55*(100-result.M) + .30*(100-result.L)).round(2)
    return result


def weight_grid(data: pd.DataFrame) -> pd.DataFrame:
    """Все неотрицательные целочисленные тройки в процентах с суммой 100."""
    grid = np.array([(a,m,100-a-m) for a in range(101) for m in range(101-a)])
    out = pd.DataFrame(grid,columns=["A","M","L"])
    for year in YEARS:
        part = data.loc[data.target_year.eq(year)]
        features = 100 - part[["A","M","L"]].to_numpy()
        labels = part.observed.eq("DECLINING").to_numpy()
        n = int(labels.sum())
        if not 0 < n < len(part):
            raise ValueError("Нельзя оценить ранжирование без обоих классов")
        # Числа компонентов уже округлены до сотых. Считаем в целых сотых до финального округления.
        scores = np.rint(np.rint(features*100).astype(np.int64) @ grid.T / 100)
        ranks = rankdata(scores, axis=0, method="average")
        out[str(year)] = (ranks[labels].sum(axis=0) - n*(n+1)/2) / (n*(len(labels)-n))
    out["mean_auc"] = out[[str(i) for i in YEARS]].mean(axis=1)
    return out


def describe(scores: pd.DataFrame) -> None:
    cols = ["A","M","L"]
    ref = scores.loc[scores[cols].eq(CURRENT).all(axis=1)].iloc[0]
    print("Текущая формула", ref.round(5).to_dict())
    print("Лучше по средней AUC", int((scores.mean_auc > ref.mean_auc).sum()), "из", len(scores))
    print("Максимум на этих данных", scores.loc[scores.mean_auc.idxmax()].round(5).to_dict())
    for test in (2025,2026):
        past = [str(year) for year in YEARS if year < test]
        winner = scores.loc[scores[past].mean(axis=1).idxmax()]
        print("Проверка на следующем году",test,tuple(winner[cols].astype(int)),
              round(winner[str(test)],5),"исходные",round(ref[str(test)],5))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache",type=Path)
    args = parser.parse_args()
    describe(weight_grid(panel(args.cache)))


if __name__ == "__main__":
    main()
