# =============================================================================
# Модуль: scripts/check_ru_market.py
# Назначение: Сравнение DI по направлениям с изменением долей навыков в вакансиях.
# Входные данные: Недельные агрегаты ru-it-jobs-radar, таблицы прогнозов прошлых лет.
# Выходные данные: Ранговая связь с долей упавших навыков, отдельно по годам.
# Зависимости: pandas, scipy, scripts.validate_core, dashboard.services.profession.
# Версия: 1.0
# =============================================================================
import argparse
from pathlib import Path
import pandas as pd
from scipy.stats import spearmanr
from dashboard.services.profession import read_vocabulary, key
from scripts.validate_core import panel, YEARS


def check(data: pd.DataFrame, folder: Path) -> None:
    names = read_vocabulary()[0]
    def label(s):
        return names.get(key(s), key(s))
    def load(kind, year):
        df = pd.read_csv(folder / f"{kind}_{year}.csv", keep_default_na=False)
        return df[df.week.str[5:7].astype(int).le(9)]
    for year in YEARS:
        periods = [year-1,year]
        posts = [load("posts", y) for y in periods]
        channels = set(posts[0].channel) & set(posts[1].channel)
        totals = [d[d.channel.isin(channels)].groupby("role").posts.sum() for d in posts]
        index = data.loc[data.target_year.eq(year)].copy()
        index["name"] = index.skill.map(label)
        index = index.drop_duplicates("name",keep=False).set_index("name").DI
        counts = []
        for y in periods:
            d = load("skills",y)
            d = d[d.channel.isin(channels)].copy()
            d["name"] = d.skill.map(label)
            d = d[d.name.isin(index.index)]
            counts.append(d.groupby(["role","name"]).posts.sum().unstack(fill_value=0))
        rows = []
        for role in counts[0].index:
            if min(t.get(role,0) for t in totals)<100 or role not in counts[1].index:
                continue
            before = counts[0].loc[role]
            use = before[before.gt(0)].index
            common = before[before.ge(10)].index
            if len(common)<3:
                continue
            old = before[common]/totals[0][role]
            new = counts[1].loc[role].reindex(common,fill_value=0)/totals[1][role]
            rows.append((role,index[use].mean(),(new < .9*old).mean()))
        frame = pd.DataFrame(rows,columns=["role","index_mean","declines"])
        print(year,len(frame),spearmanr(frame.index_mean,frame.declines),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--cache",type=Path)
    args = parser.parse_args()
    check(panel(args.cache),args.folder)
