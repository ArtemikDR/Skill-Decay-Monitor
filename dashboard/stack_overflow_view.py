"""Offline demo of the separately measured Stack Overflow benchmark."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src.analytics.stack_overflow import MIN_ANSWERED, MIN_PAID, SOURCE

RESULT_DIR = Path(__file__).resolve().parents[1] / "data/results"


@st.cache_data
def _load(annual_path, indices_path, manifest_path, versions):
    annual = pd.read_csv(annual_path)
    indices = pd.read_csv(indices_path)
    with Path(manifest_path).open(encoding="utf-8") as file:
        provenance = json.load(file)
    required_annual = {"category", "skill", "year", "answered", "mentions", "paid", "median_usd", "share"}
    required_indices = {"category", "skill", "decay_index", "classification", "share_start_pct",
                        "share_end_pct", "share_change_pp", "salary_growth_pct", "index_50_50",
                        "index_70_30", "index_paid_only", "weight_sensitive", "salary_missingness_sensitive", "usage_signal"}
    if not required_annual.issubset(annual) or not required_indices.issubset(indices):
        raise ValueError("Unexpected benchmark columns")
    return annual, indices, provenance


def render_stack_overflow():
    st.header("Технологии разработчиков США: 2023–2025")
    st.caption(
        "Stack Overflow Developer Survey · профессиональные разработчики в США. "
        "Источники не объединены: эти показатели не измеряют вакансии hh.ru."
    )
    paths = [RESULT_DIR / name for name in
             ("stackoverflow_annual.csv", "stackoverflow_indices.csv", "stackoverflow_provenance.json")]
    try:
        annual, indices, provenance = _load(*paths, tuple(path.stat().st_mtime_ns for path in paths))
    except (OSError, ValueError, UnicodeError):
        st.error("Не удалось загрузить готовые сводки Stack Overflow. Пересоберите их по инструкции в README.")
        return
    if indices.empty:
        st.info("В сводке нет технологий, прошедших проверку сопоставимости.")
        return

    left, middle, right = st.columns(3)
    left.metric("Технологий с индексом", len(indices))
    middle.metric("Годовых волн опроса", len(provenance["years"]))
    right.metric("Меняют статус при смене весов", int(indices["weight_sensitive"].sum()))
    st.caption(f"В каждом году: минимум {MIN_ANSWERED} ответов на вопрос категории и "
               f"{MIN_PAID} валидных зарплат среди указавших технологию.")

    categories = sorted(indices["category"].unique())
    category = st.selectbox("Категория технологий", ["Все", *categories], key="so_category")
    selected = indices if category == "Все" else indices[indices["category"].eq(category)]
    options = {f"{row.skill} · {row.category}": (row.category, row.skill)
               for row in selected.itertuples()}
    default = next((i for i, (_, name) in enumerate(options.values()) if name == "Python"), 0)
    choice = st.selectbox("Технология в исследовании Stack Overflow", list(options), index=default, key="so_skill")
    selected_category, skill = options[choice]
    history = annual[annual["category"].eq(selected_category) & annual["skill"].eq(skill)].sort_values("year")
    ranking = selected[selected["category"].eq(selected_category) & selected["skill"].eq(skill)].iloc[0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Экспериментальный DI", f"{ranking.decay_index:.3f}")
    c2.metric("Изменение доли, п. п.", f"{ranking.share_change_pp:+.2f}")
    c3.metric("Изменение медианной ЗП", f"{ranking.salary_growth_pct:+.1f}%")
    st.caption(f"Сигнал по использованию: {ranking.usage_signal.lower()}. "
               "Сравниваем интервалы долей внутри опроса; они не описывают весь рынок труда.")
    if ranking.weight_sensitive or ranking.salary_missingness_sensitive:
        st.warning("Статус этой технологии меняется при выборе других весов или знаменателя. "
                   "Не стоит трактовать его как устойчивый вывод.")
    detail = history.assign(share_percent=history["share"] * 100).rename(columns={
        "year": "Год", "answered": "Ответили на вопрос", "mentions": "Указали технологию",
        "paid": "Валидные зарплаты", "median_usd": "Годовая медиана, USD",
        "share_percent": "Доля, %",
    })
    left, right = st.columns(2)
    left.line_chart(detail, x="Год", y="Доля, %")
    right.line_chart(detail, x="Год", y="Годовая медиана, USD")
    st.dataframe(detail[["Год", "Ответили на вопрос", "Указали технологию", "Валидные зарплаты",
                         "Доля, %", "Годовая медиана, USD"]], hide_index=True)
    st.caption("Зарплата относится к людям, указавшим технологию; это не доплата за навык.")

    with st.expander("Рейтинг, альтернативные веса и выгрузка"):
        table = selected.rename(columns={
            "skill": "Технология", "category": "Категория", "decay_index": "DI 60/40",
            "classification": "Статус", "usage_signal": "Сигнал использования", "index_50_50": "DI 50/50",
            "index_70_30": "DI 70/30", "index_paid_only": "DI только с зарплатой",
            "weight_sensitive": "Чувствителен к весам",
            "salary_missingness_sensitive": "Чувствителен к пропускам зарплаты",
        })
        st.dataframe(table[["Технология", "Категория", "Статус", "Сигнал использования", "DI 60/40", "DI 50/50",
                            "DI 70/30", "DI только с зарплатой", "Чувствителен к весам",
                            "Чувствителен к пропускам зарплаты"]], hide_index=True)
        st.download_button("Скачать выбранный рейтинг", selected.to_csv(index=False).encode("utf-8-sig"),
                           "stackoverflow_indices.csv", "text/csv")
    st.markdown(f"[Официальный источник данных]({SOURCE}) · ODbL 1.0; исходные ячейки DbCL 1.0.")
