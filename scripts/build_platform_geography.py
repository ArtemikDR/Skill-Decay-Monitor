# =============================================================================
# Модуль: scripts/build_platform_geography.py
# Назначение: Сверка динамики GitHub для платформ по состоянию на год выдачи.
# Входные данные: Выпуски Innovation Graph в папках по хешу и агрегаты опросов.
# Выходные данные: Проверка совпадения всех строк ML/data/v28_platforms.csv.
# Зависимости: pandas, numpy, ML.forecast_v28.
# Версия: 1.0
# =============================================================================
"""Сверка локальных срезов github/innovationgraph. К сети скрипт не обращается."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ML import forecast_v25 as m, forecast_v28 as model

SNAPSHOTS = {
    2024: "df08f35529346988283f6f3c4df3b6ef17a64b48",
    2025: "8f7b24a39d386e63bbeae067ac5185158c19996c",
    2026: "9dd7cfeb2fa4fb4829b120853a29164f4ead11b6",
    2027: "8d31adc0dd85e8580c2e4659a3c5ddc888abdc44",
}

ALIASES = {
    "amazon web services (aws)": "aws", "microsoft azure": "azure", "digital ocean": "digitalocean",
    "docker / docker compose": "docker", "google cloud": "google-cloud",
    "oracle cloud infrastructure (oci)": "oracle-cloud", "ibm cloud or watson": "ibm-cloud",
    "ibm cloud": "ibm-cloud",
}


def build(year, developer_file, topic_file):
    def first_quarter(path):
        df = pd.read_csv(path, keep_default_na=False)
        return df[(df.quarter == 1) & (df.iso2_code != "EU") & df.year.isin([year-2, year-1])]

    developers = first_quarter(developer_file).pivot(
        index="iso2_code", columns="year", values="developers").dropna()
    topics = first_quarter(topic_file).pivot_table(
        index=["topic", "iso2_code"], columns="year", values="num_pushers", aggfunc="sum").dropna()
    rates = topics.div(developers, level="iso2_code").dropna()
    change = np.log(rates[year-1] / rates[year-2])
    if not np.isfinite(change).all():
        raise ValueError("Недопустимый темп в данных GitHub")
    by_topic = change.groupby(level=0).agg(["median","size"])
    by_topic.index = by_topic.index.str.lower()
    raw = pd.read_csv(m.SOURCE / "survey.csv")
    data = raw[(raw.source_year == year-1) & raw.category.eq("Platforms")][m.KEYS].copy()
    data["topic"] = data.skill.str.lower().replace(ALIASES)
    data["median"] = data.topic.map(by_topic["median"])
    data["n"] = data.topic.map(by_topic["size"]).fillna(0).astype(int)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Папки <7 знаков хеша>/data/")
    parser.add_argument("--latest", type=Path, nargs=2, metavar=("DEVELOPERS","TOPICS"),
                        help="Отдельные файлы 8d31adc для 2027 года")
    args = parser.parse_args()
    saved = pd.read_csv(model.SOURCE)
    for year, commit in SNAPSHOTS.items():
        folder = args.root / commit[:7] / "data"
        paths = args.latest if year == 2027 and args.latest else (folder / "developers.csv", folder / "topics.csv")
        actual = build(year, *paths)
        expected = saved.loc[saved.source_year == year-1]
        pd.testing.assert_frame_equal(actual.reset_index(drop=True), expected.reset_index(drop=True),
                                      check_exact=False, atol=1e-12, rtol=1e-12)
        model.platform_evidence(year)
        print(year, commit[:7], f"{actual.n.gt(0).sum()} из {len(actual)} с сигналом, таблица сверена")


if __name__ == "__main__":
    main()
