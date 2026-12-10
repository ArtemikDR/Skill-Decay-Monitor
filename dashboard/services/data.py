# =============================================================================
# Модуль: dashboard/services/data.py
# Назначение: Подготовка исторического каталога навыков и расчётных метрик.
# Входные данные: CSV с вакансиями и заработными платами.
# Выходные данные: История зарплат, спроса и индексов в формате словаря.
# Зависимости: pandas, src.analytics.metrics_calculator, src.analytics.skill_extractor.
# Версия: 0.9
# =============================================================================
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd

from src.analytics.metrics_calculator import MetricsCalculator
from src.analytics.skill_extractor import SkillExtractor

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "data" / "Initial data" / "ai_jobs_salaries_clean.csv"


@cache
def history_catalog() -> dict[str, Any]:
    frame = pd.read_csv(DATASET, low_memory=False)
    for field in ("salary_in_usd", "work_year"):
        frame[field] = pd.to_numeric(frame[field], errors="coerce")
    frame = SkillExtractor().process_dataframe(frame.dropna(subset=["salary_in_usd", "work_year"]))
    matches = frame["extracted_skills"].explode().dropna()
    histories = {}
    for skill, entries in matches.groupby(matches):
        rows = frame.loc[entries.index.unique()]
        history = MetricsCalculator(rows).get_skill_history(skill)
        history["total_vacancies"] = len(rows)
        histories[skill] = history
    return {
        "records": len(frame),
        "median": float(frame["salary_in_usd"].median()),
        "period": [int(frame["work_year"].min()), int(frame["work_year"].max())],
        "skills": histories,
    }
