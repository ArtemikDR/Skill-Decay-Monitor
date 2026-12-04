# =============================================================================
# Модуль: metrics_calculator.py
# Назначение: Ядро аналитики. Рассчитывает количественные метрики устаревания
#             навыков на основе исторических данных о вакансиях и зарплатах.
# Ключевые метрики: Salary Growth Rate (SGR), Demand Velocity (DV), Decay Index (DI).
# Классификация: RISING, STABLE, DECLINING, OBSOLETE.
# Входные данные: DataFrame с колонками work_year, salary_in_usd, extracted_skills.
# Выходные данные: DataFrame с итоговыми метриками и категориями навыков.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.3.0
# =============================================================================
import pandas as pd
import numpy as np
from typing import Dict


class MetricsCalculator:
    MIN_YEAR_ROWS = 30
    MIN_SKILL_SALARIES = 10
    RESULT_COLUMNS = [
        "skill", "salary_growth_rate", "demand_velocity", "decay_index", "classification",
        "first_year", "last_year", "first_count", "last_count", "first_total", "last_total",
        "first_share", "last_share", "matched_rows", "eligible_years", "reason",
    ]
    INSUFFICIENT = "Нужны два года с 30 записями опроса и 10 валидными зарплатами по навыку в каждом."

    def __init__(self, df: pd.DataFrame): #принимает датасетс данными о работах семпаев(который мы сделали новый)
        self.df = df.copy() #чтобы исходняк не трогали создаем копию в селф(харм) (принцип иммутабельности)
        years = pd.to_numeric(self.df['work_year'], errors='coerce')
        valid_year = np.isfinite(years) & (years % 1 == 0) & years.between(1900, 2100)
        self.df = self.df.loc[valid_year].copy()
        self.df['work_year'] = years.loc[valid_year].astype(int).to_numpy()
        salary = pd.to_numeric(self.df['salary_in_usd'], errors='coerce')
        self.df['salary_in_usd'] = salary.where(np.isfinite(salary) & salary.gt(0))
        self._year_totals = self.df.groupby('work_year').size()
        self._skills = (
            self.df.assign(extracted_skills=self.df['extracted_skills'].map(
                lambda value: list(dict.fromkeys(x for x in value if isinstance(x, str) and x.strip()))
                if isinstance(value, (list, tuple, set)) else []
            )).explode('extracted_skills').dropna(subset=['extracted_skills'])
        )

    def _skill_years(self, skill: str) -> pd.DataFrame:
        skill_data = self._skills[self._skills['extracted_skills'].eq(skill)]
        yearly = skill_data.groupby('work_year').agg(
            median_salary=('salary_in_usd', 'median'),
            valid_salaries=('salary_in_usd', 'count'),
            vacancy_count=('salary_in_usd', 'size'),
        )
        yearly['year_total'] = self._year_totals.reindex(yearly.index)
        yearly['share'] = yearly['vacancy_count'] / yearly['year_total']
        return yearly

    def _eligible(self, yearly: pd.DataFrame) -> pd.DataFrame:
        return yearly.loc[
            (yearly['year_total'] >= self.MIN_YEAR_ROWS)
            & (yearly['valid_salaries'] >= self.MIN_SKILL_SALARIES)
        ]

    def calculate_salary_growth_rate(self, skill: str) -> Dict:
        eligible = self._eligible(self._skill_years(skill))
        if len(eligible) < 2:
            return {"error": self.INSUFFICIENT}
        return self._salary_growth(skill, eligible)

    @staticmethod
    def _salary_growth(skill, eligible):
        first_year, last_year = int(eligible.index[0]), int(eligible.index[-1])
        first_value, last_value = eligible['median_salary'].iloc[[0, -1]]
#Формула Salary Growth Rate (SGR) — темп роста зарплаты в процентах
        sgr = ((last_value - first_value) / first_value) * 100 #кон - нач зарплата делить на начальную в процентах
        if not np.isfinite(sgr):
            return {"error": "Не удалось рассчитать изменение зарплаты."}
        return {
            "skill": skill, "first_year": first_year, "last_year": last_year,
            "first_median": first_value, "last_median": last_value,
            "salary_growth_rate": float(sgr),
        }

    def calculate_demand_velocity(self, skill: str) -> Dict: #на вход навык на выход слоавь спроса на навык
        eligible = self._eligible(self._skill_years(skill))
        if len(eligible) < 2:
            return {"error": self.INSUFFICIENT}
        return self._share_ratio(skill, eligible)

    @staticmethod
    def _share_ratio(skill, eligible):
        first, last = eligible.iloc[0], eligible.iloc[-1]
        first_share, last_share = float(first['share']), float(last['share'])
#Формула Demand Velocity
        # Используем отношение долей записей в опросе, а не отношение сырых чисел.
        return {
            "skill": skill, "first_year": int(eligible.index[0]), "last_year": int(eligible.index[-1]),
            "first_count": int(first['vacancy_count']), "last_count": int(last['vacancy_count']),
            "first_total": int(first['year_total']), "last_total": int(last['year_total']),
            "first_share": first_share, "last_share": last_share,
            "demand_velocity": last_share / first_share,
        }

    def calculate_decay_index(self, skill: str) -> Dict:
        return self._calculate(skill, self._skill_years(skill))

    def _calculate(self, skill: str, yearly: pd.DataFrame) -> Dict:
        eligible = self._eligible(yearly)
        matched_rows = int(yearly['vacancy_count'].sum())
        if len(eligible) < 2:
            return {"skill": skill, "classification": "UNKNOWN", "decay_index": None,
                    "matched_rows": matched_rows, "eligible_years": len(eligible),
                    "reason": self.INSUFFICIENT if matched_rows else "Нет упоминаний в доступном тексте опроса."}
        sgr_data = self._salary_growth(skill, eligible)
        if "error" in sgr_data:
            return {"skill": skill, "classification": "UNKNOWN", "decay_index": None,
                    "matched_rows": matched_rows, "eligible_years": len(eligible), "reason": sgr_data["error"]}
        dv_data = self._share_ratio(skill, eligible)
        decay_index = self.index_from_changes(sgr_data["salary_growth_rate"], dv_data["demand_velocity"])
        ratio = dv_data["demand_velocity"]

        return {
            **dv_data,
            "salary_growth_rate": round(sgr_data["salary_growth_rate"], 2),
            "demand_velocity": round(ratio, 4),
            "decay_index": round(decay_index, 2),
            "classification": self._classify_skill(decay_index),
            "matched_rows": matched_rows,
            "eligible_years": len(eligible),
        }

    @staticmethod
    def index_from_changes(salary_growth, share_ratio, salary_weight=0.6):
        sgr_norm = max(0, min(1, (salary_growth + 50) / 100)) #нормализируем значние(из процентов) к 0-1 и образаем если не попадает в диапазон
        # При неизменных долях ratio = 1 и оба нормированных показателя нейтральны (0.5).
        dv_norm = share_ratio / (1 + share_ratio)
        #чем ниже эта переменная тем лучше  значит что навык жив
        return 1 - (sgr_norm * salary_weight + dv_norm * (1 - salary_weight))

    @staticmethod
    def _classify_skill(decay_index: float) -> str: #принимает на вход индекс работы и темп роста зп
        # Пороги эвристические. Классификация выполняется до округления для вывода.
        if decay_index < 0.35:
            return "RISING"
        if decay_index <= 0.65:
            return "STABLE"
        if decay_index < 0.85:
            return "DECLINING"
        return "OBSOLETE"

    def get_skill_history(self, skill: str) -> Dict:
        """История упоминаний и валидных зарплат в опросе."""
        yearly = self._skill_years(skill)
        if yearly.empty:
            return {"error": "Навык не найден в датасете"}
        # Считаем метрики
        metrics = self._calculate(skill, yearly)
        return {
            **{column: metrics.get(column) for column in self.RESULT_COLUMNS},
            "years": yearly.index.tolist(),
            "median_salaries": [round(x) if pd.notna(x) else None for x in yearly['median_salary']],
            "vacancy_counts": yearly['vacancy_count'].tolist(),
            "year_totals": yearly['year_total'].tolist(),
            "valid_salary_counts": yearly['valid_salaries'].tolist(),
            "share_percent": (yearly['share'] * 100).tolist(),
            "total_vacancies": int(yearly['vacancy_count'].sum()),
        }

    def analyze_all_skills(self, known_skills=None) -> pd.DataFrame: #анализирует все навыки и вернет датасет
        all_skills = sorted(set(self._skills['extracted_skills'].unique()) | set(known_skills or ())) #множество без дубликатов
        results = []
        for skill in all_skills:
            metrics = self.calculate_decay_index(skill) #считем коэф для навыка
            results.append(metrics)
        return pd.DataFrame(results, columns=self.RESULT_COLUMNS).sort_values(
            'decay_index', ascending=False, kind='stable', na_position='last'
        ) #делаем из словаря таблицу и сортируем по убыванию

# Комментарии автора к прежней реализации изменённых блоков.
#принимаем скилл а вернем словарь с метриками цыфрами для введнего навфка
#берем новую колонку и проверяем есть ли навык в списке и оставляем ток трушных
#если ниче нет прям
#медиана заработка в долларах,группируем по годам работы и берем медиану из зарплаты тк среднее мб с вбросами
#индекс это год а значение это зарплата
#если меньше 2 лет информации наблюдения
#первый и последний элементы списка по годам
#первый и последний зп списка по годам
#округления до 2 знаков
#оставляем только  нужное
#тоже
#сортируем то что вышло по году и считаем сколько их по годам
#индекс год а значение кол-во вакансий
#не хватает ланных(тоже самое)
#защита,первое это сколько вакансий стало делить на сколько было
#словарь спроса
#вызываем прошлые методы для словарей
#обр недостаточное кол-во данных
#тоже самое к 0-1
#
# Группировка по годам
#проверка на список
#добавляем то чего нет
#если без ошибок то добавляем
