# =============================================================================
# Модуль: ML/forecast_v31.py
# Назначение: Контроль направления для редакторов, выпуск 2027 и сверка на 2026.
# Входные данные: Годовые волны v30 и обезличенные данные поставщиков моделей.
# Выходные данные: Индексы по прежним формулам и отдельная ретроспектива по навыкам.
# Зависимости: requirements-ml.txt, ML.forecast_v30.
# Версия: 1.0
# =============================================================================
"""Сверка выпуска без перезаписи. Данные проверки не участвуют в прогнозе."""

import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

if __package__:
    from . import forecast_v30 as previous
else:
    import forecast_v30 as previous

base, extension, evaluation = previous.base, previous.extension, previous.evaluation
PROVIDERS = base.DATA / "v31_llm.csv"
OUTPUT = base.DATA / "forecast_2027_v31.csv"
CHECK = base.DATA / "validation_2026_v31.csv"
TEAM = "Stack Internal / Stack Overflow for Teams"
SKIP = {"Cascade", "Luel", "Microsoft", "Snowflake", "xAI"}


def confirm_editors(year: int, issued: pd.DataFrame, waves: pd.DataFrame) -> pd.DataFrame:
    """При переносе на IDE сверяем слабый сигнал с двумя предыдущими волнами."""
    if issued.empty or not issued.source_year.eq(year - 1).all():
        raise ValueError("Неверный год дополнительного прогноза")
    cols = base.PAIR + ["adoption", "log_answered", "wanted"]
    prior = waves.loc[waves.source_year.eq(year - 2) & waves.category.eq("IDE"), cols]
    data = issued.merge(prior, how="left", on=base.PAIR, suffixes=("", "_old"), validate="1:1", sort=False)
    sign = data.status.map({"DECLINING": -1, "STABLE": 0, "RISING": 1})
    n, m = np.expm1(data.log_answered), np.expm1(data.log_answered_old)
    a, b = data.adoption, data.adoption_old
    noise = np.sqrt(a * (1-a) / n + b * (1-b) / m)
    # Отсутствие предшествующего года не считается ни ростом, ни спадом.
    against = (sign * (a-b) < -1.96 * noise) & (sign * (data.wanted-data.wanted_old) < 0)
    weak = data.predicted_growth.abs().le(.10)
    result = issued.copy()
    result.loc[(data.category.eq("IDE") & against & weak).to_numpy(), "status"] = "STABLE"
    return result


def compare(year: int, primary: pd.DataFrame, tools: pd.DataFrame, extra: pd.DataFrame) -> pd.DataFrame:
    """Категория и название должны совпасть. Факт присоединяется после выдачи прогноза."""
    core = base.observed(year, evaluation.site_population(primary), pd.read_csv(base.SOURCE / "survey.csv"))
    adjusted = extension.eligible(confirm_editors(year, tools, extra))
    editors = base.observed(year, adjusted, extra)
    if (len(core), len(editors)) != {2024: (134,33), 2025: (101,16), 2026: (132,21)}[year]:
        raise ValueError("Изменился состав исторической проверки")
    scored = pd.concat([core, editors], ignore_index=True)
    scored["predicted_growth"] = (100 * scored.predicted_growth).round(2) / 100
    return scored


def retrospective(scored: pd.DataFrame) -> str:
    if (len(scored) != 153 or not scored.target_year.eq(2026).all() or scored.duplicated(base.PAIR).any()
            or not scored.status.isin(base.LABELS).all() or not scored.observed.isin(base.LABELS).all()):
        raise ValueError("Неполная проверка 2026 года")
    result = scored[base.PAIR + ["status","observed"]].copy()
    result["growth_pct"] = (100 * (scored.adoption_next / scored.adoption - 1)).round(2)
    return result.sort_values(base.PAIR).to_csv(index=False, lineterminator="\n")


def additional(tools: pd.DataFrame, providers: pd.DataFrame) -> pd.DataFrame:
    """Ранги внутри каждого вопроса считаем до удаления неоднозначных ответов."""
    if (set(providers.category) != {"LLM"} or len(providers) != 22 or not SKIP <= set(providers.skill)
            or not providers.source_year.eq(2026).all() or not tools.source_year.eq(2026).all()):
        raise ValueError("Изменился состав исходных вопросов")
    rows = pd.concat([tools.loc[tools.category.eq("KnowMgmt")], providers], ignore_index=True)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "forecast.csv"
        rows[base.PAIR + ["adoption","loyalty","predicted_growth","predicted_status"]].to_csv(path, index=False)
        with redirect_stdout(StringIO()):
            indices = evaluation.loyalty_index.main(path, directory, 2026)
    result = indices.merge(rows[base.PAIR + ["status"]], on=base.PAIR, validate="1:1")
    keep = result.category.eq("LLM") & ~result.skill.isin(SKIP)
    result = result.loc[keep | (result.category.eq("KnowMgmt") & result.skill.eq(TEAM))]
    if len(result) != 18 or result.isna().any().any():
        raise ValueError("Пропуски в новых индексах")
    return result.sort_values(base.PAIR)


def release(primary: pd.DataFrame, tools: pd.DataFrame, providers: pd.DataFrame, extra: pd.DataFrame) -> str:
    tools = confirm_editors(2027, tools, extra)
    original = evaluation.release(primary)
    original += extension.release(tools).to_csv(index=False, header=False, lineterminator="\n")
    if original != previous.OUTPUT.read_text(encoding="utf-8-sig"):
        raise ValueError("Изменились ранее выпущенные 285 прогнозов")
    new = additional(tools, providers)
    names = pd.concat([pd.read_csv(previous.OUTPUT).skill, new.skill])
    if names.str.casefold().duplicated().any():
        raise ValueError("Повтор технологий в разных категориях")
    return original + new.to_csv(index=False, header=False, lineterminator="\n")


def verify(path: Path, text: str, folder: Path | None) -> None:
    print(path.name, sha256(text.encode()).hexdigest(), flush=True)
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / path.name).open("x", encoding="utf-8", newline="") as stream:
            stream.write(text)
    elif path.read_text(encoding="utf-8-sig") != text:
        raise ValueError(f"{path.name} отличается от пересчёта")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Сверить 2024–2026 годы")
    parser.add_argument("--export-dir", type=Path, help="Сохранить в новые файлы")
    args = parser.parse_args()
    extra = pd.read_csv(extension.SOURCE)
    years = []
    for year in ((2024,2025,2026) if args.check else (2026,)):
        data = compare(year, previous.predict(year), extension.predict(year, extra), extra)
        evaluation.report(str(year), data)
        years.append(data)
    if args.check:
        evaluation.report("2024–2026", pd.concat(years))
    verify(CHECK, retrospective(years[-1]), args.export_dir)
    body = release(previous.predict(2027), extension.predict(2027, extra),
                   extension.predict(2027, pd.read_csv(PROVIDERS)), extra)
    verify(OUTPUT, body, args.export_dir)


if __name__ == "__main__":
    main()
