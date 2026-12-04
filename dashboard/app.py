import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from pathlib import Path

from dashboard.stack_overflow_view import render_stack_overflow
from src.analytics.skill_extractor import SkillExtractor
from src.analytics.metrics_calculator import MetricsCalculator
from src.parsers.hh_api_client import HHApiClient
from src.analytics.hh_analyzer import HHAnalyzer

BG_COLOR_DARK = "#16251c"
CARD_COLOR_DARK = "#1a2f24"
TEXT_COLOR_DARK = "#e0f2f1"
ACCENT_CYAN = "#2dd4bf"
RISING_COLOR = "#34d399"
STABLE_COLOR = "#60a5fa"
DECLINING_COLOR = "#fbbf24"
OBSOLETE_COLOR = "#f87171"

BG_COLOR_LIGHT = "#ffffff"
CARD_COLOR_LIGHT = "#f8f9fa"
TEXT_COLOR_LIGHT = "#212529"
ACCENT_BLUE_LIGHT = "#0d6efd"

if 'theme' not in st.session_state:
    st.session_state.theme = 'dark'

if st.session_state.theme == 'dark':
    BG_COLOR = BG_COLOR_DARK
    CARD_COLOR = CARD_COLOR_DARK
    TEXT_COLOR = TEXT_COLOR_DARK
    ACCENT_COLOR = ACCENT_CYAN
else:
    BG_COLOR = BG_COLOR_LIGHT
    CARD_COLOR = CARD_COLOR_LIGHT
    TEXT_COLOR = TEXT_COLOR_LIGHT
    ACCENT_COLOR = ACCENT_BLUE_LIGHT

st.set_page_config(
    page_title="Skill Decay Monitor",
    layout="wide",
    page_icon="📉"
)

st.markdown(f"""
<style>
    /* Основной фон */
    .stApp {{
        background-color: {BG_COLOR} !important;
        color: {TEXT_COLOR} !important;
        transition: all 0.3s ease;
    }}

    /* Скрываем header */
    header[data-testid="stHeader"] {{
        background-color: {BG_COLOR} !important;
    }}

    /* Тумблер темы */
    .theme-toggle {{
        position: fixed;
        top: 20px;
        right: 20px;
        z-index: 9999;
        background: {CARD_COLOR};
        padding: 10px 20px;
        border-radius: 25px;
        border: 2px solid {ACCENT_COLOR};
        box-shadow: 0 4px 15px rgba(0,0,0,0.3);
    }}

    /* Кнопки */
    .stButton>button {{
        background-color: {ACCENT_COLOR};
        color: white;
        border: none;
        border-radius: 8px;
        padding: 0.6rem 1.2rem;
        font-weight: 600;
        font-size: 16px;
        transition: all 0.3s ease;
    }}
    .stButton>button:hover {{
        transform: scale(1.05);
        box-shadow: 0 0 20px {ACCENT_COLOR};
    }}

    /* Поисковая строка с RGB-анимацией */
    .stTextInput>div>div>input {{
        background-color: {CARD_COLOR};
        color: {TEXT_COLOR};
        border: 2px solid {ACCENT_COLOR};
        border-radius: 10px;
        padding: 12px;
        font-size: 16px;
        animation: rgb-border 3s infinite;
    }}

    @keyframes rgb-border {{
        0% {{ border-color: #34d399; box-shadow: 0 0 10px rgba(52, 211, 153, 0.5); }}
        33% {{ border-color: #2dd4bf; box-shadow: 0 0 10px rgba(45, 212, 191, 0.5); }}
        66% {{ border-color: #60a5fa; box-shadow: 0 0 10px rgba(96, 165, 250, 0.5); }}
        100% {{ border-color: #34d399; box-shadow: 0 0 10px rgba(52, 211, 153, 0.5); }}
    }}

    /* Метрики */
    .stMetric {{
        background-color: {CARD_COLOR};
        padding: 1.5rem;
        border-radius: 12px;
        border-left: 5px solid {ACCENT_COLOR};
        box-shadow: 0 4px 12px rgba(0,0,0,0.2);
    }}
    .stMetric label {{
        color: {TEXT_COLOR} !important;
        font-weight: 600;
    }}
    .stMetric div[data-testid="stMetricValue"] {{
        color: {ACCENT_COLOR} !important;
    }}

    /* Заголовки */
    h1, h2, h3, h4, h5, h6 {{
        color: {TEXT_COLOR} !important;
        font-weight: 700;
    }}

    /* Вкладки */
    .stTabs [data-baseweb="tab-list"] {{
        gap: 10px;
    }}
    .stTabs [data-baseweb="tab"] {{
        background-color: {CARD_COLOR};
        color: {TEXT_COLOR};
        border-radius: 8px;
        padding: 12px 24px;
        font-weight: 600;
        border: 2px solid transparent;
    }}
    .stTabs [aria-selected="true"] {{
        background-color: {ACCENT_COLOR};
        color: white;
        border-color: {ACCENT_COLOR};
    }}

    /* Таблицы - НЕОНОВО-БИРЮЗОВЫЕ */
    .dataframe {{
        color: {TEXT_COLOR} !important;
        background-color: {CARD_COLOR} !important;
        border-radius: 10px;
        overflow: hidden;
        box-shadow: 0 4px 15px rgba(45, 212, 191, 0.2);
    }}
    .dataframe th {{
        background-color: {ACCENT_COLOR} !important;
        color: white !important;
        font-weight: 700;
        padding: 12px;
        border: none;
    }}
    .dataframe td {{
        background-color: {CARD_COLOR} !important;
        color: {TEXT_COLOR} !important;
        padding: 10px;
        border-bottom: 1px solid rgba(45, 212, 191, 0.2);
    }}
    .dataframe tr:hover td {{
        background-color: rgba(45, 212, 191, 0.1) !important;
    }}

    /* Pie chart legend - делаем ярче */
    .legend text {{
        fill: {TEXT_COLOR} !important;
        font-size: 14px !important;
        font-weight: 600 !important;
    }}

    /* Expander */
    .streamlit-expanderHeader {{
        background-color: {CARD_COLOR};
        color: {TEXT_COLOR};
        border-radius: 8px;
        border: 1px solid {ACCENT_COLOR};
    }}

    /* Spinner */
    .stSpinner {{
        color: {ACCENT_COLOR};
    }}
</style>
""", unsafe_allow_html=True)

col_toggle1, col_toggle2 = st.columns([10, 1])
with col_toggle2:
    theme_icon = "🌙" if st.session_state.theme == 'dark' else "☀️"
    if st.button(f"{theme_icon}", key="theme_toggle", help="Переключить тему"):
        st.session_state.theme = 'light' if st.session_state.theme == 'dark' else 'dark'
        st.rerun()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
US_DATASET = PROJECT_ROOT / 'data' / 'Initial data' / 'ai_jobs_salaries_clean.csv'

st.title(" Skill Decay Monitor")
st.markdown("### Аналитическая платформа устаревания и роста навыков")

tab_survey, tab_us, tab_ru = st.tabs([
    "📊 Stack Overflow: технологии США",
    "🌍 Зарплатная статистика (2020–2025)",
    "🇷🇺 Российский рынок (hh.ru API)"
])

with tab_survey:
    render_stack_overflow()

with tab_us:
    st.header("Зарплатная статистика IT (2020–2025)")


    @st.cache_data
    def load_us_data(file_version):
        if not US_DATASET.exists():
            st.error(f"Файл не найден: {US_DATASET}")
            return pd.DataFrame()

        try:
            df = pd.read_csv(US_DATASET, low_memory=False)
        except (OSError, pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeError):
            st.error("Не удалось прочитать CSV. Проверьте файл данных, его кодировку и права доступа.")
            return pd.DataFrame()

        if not {'salary_in_usd', 'work_year'}.issubset(df.columns):
            st.error("В зарплатном CSV нет обязательных столбцов.")
            return pd.DataFrame()
        df['salary_in_usd'] = pd.to_numeric(df['salary_in_usd'], errors='coerce')
        df['work_year'] = pd.to_numeric(df['work_year'], errors='coerce')
        df = df.loc[df['work_year'].between(1900, 2100) & df['work_year'].mod(1).eq(0)]
        df['salary_in_usd'] = df['salary_in_usd'].where(
            df['salary_in_usd'].gt(0) & df['salary_in_usd'].lt(float('inf'))
        )

        extractor = SkillExtractor()
        df = extractor.process_dataframe(df)

        return df


    def file_version(path):
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None

    df_us = load_us_data(file_version(US_DATASET))

    if df_us.empty:
        st.error("Не удалось загрузить зарплатный датасет")
    else:
        calc_us = MetricsCalculator(df_us)

        all_skills_us = set()
        for s in df_us['extracted_skills']:
            if isinstance(s, list):
                all_skills_us.update(s)

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Всего записей", f"{len(df_us):,}")
        col2.metric("Уникальных навыков", len(all_skills_us))
        col3.metric("Период",
                    f"{int(df_us['work_year'].min())}–{int(df_us['work_year'].max())}")
        median_salary_us = df_us['salary_in_usd'].median() if df_us['salary_in_usd'].notna().any() else None
        col4.metric("Медианная ЗП", f"${int(median_salary_us):,}" if median_salary_us is not None else "Нет данных")

        st.markdown("---")

        query_us = st.text_input(
            "Введите навык:",
            placeholder="Python, Azure, MLOps..."
        )

        if query_us:
            matches = [s for s in sorted(all_skills_us)
                       if query_us.lower() in s.lower()]
            if matches:
                query_us = st.selectbox("Выберите из найденных:", matches)

        if st.button("🔍 Проанализировать навык", type="primary") and query_us:
            history = calc_us.get_skill_history(query_us)

            if "error" in history:
                st.error(history["error"])
            else:
                cls = history["classification"]
                labels = {
                    "RISING": "🟢 Растущий",
                    "STABLE": "🔵 Стабильный",
                    "DECLINING": "🟠 Угасающий",
                    "OBSOLETE": "🔴 Сильное снижение в выборке",
                    "UNKNOWN": "⚪ Недостаточно данных"
                }

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Статус", labels.get(cls, cls))
                def metric_text(value, spec, suffix=""):
                    return "Нет данных" if value is None else f"{value:{spec}}{suffix}"

                c2.metric("Изменение медианной ЗП",
                          metric_text(history['salary_growth_rate'], '.1f', '%'))
                c3.metric("Изменение доли упоминаний",
                          metric_text(history['demand_velocity'], '.2f', '×'))
                c4.metric("Decay Index", metric_text(history['decay_index'], '.2f'))
                if history['reason']:
                    st.info(history['reason'])
                else:
                    st.caption(
                        f"{history['first_year']}: {history['first_count']} из {history['first_total']}; "
                        f"{history['last_year']}: {history['last_count']} из {history['last_total']}. "
                        "Это доли записей зарплатного опроса, а не всего рынка."
                    )
                st.dataframe(pd.DataFrame({
                    'Год': history['years'], 'Упоминаний': history['vacancy_counts'],
                    'Всего записей за год': history['year_totals'],
                    'С валидной зарплатой': history['valid_salary_counts'],
                    'Доля, %': [round(p, 3) for p in history['share_percent']],
                }), hide_index=True)

                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=history["years"],
                    y=history["median_salaries"],
                    mode="lines+markers",
                    name="Зарплата, USD",
                    line=dict(color=ACCENT_COLOR, width=3),
                    marker=dict(size=10, color=ACCENT_COLOR),
                    yaxis="y1"
                ))
                fig.add_trace(go.Bar(
                    x=history["years"],
                    y=history["share_percent"],
                    name="Доля записей, %",
                    marker_color="rgba(251, 191, 36, 0.6)",
                    yaxis="y2"
                ))
                fig.update_layout(
                    title=f"Динамика навыка «{query_us}»",
                    xaxis=dict(title="Год", dtick=1, color=TEXT_COLOR),
                    yaxis=dict(title="Зарплата, USD", side="left", color=TEXT_COLOR),
                    yaxis2=dict(title="Доля записей, %",
                                side="right", overlaying="y", color=TEXT_COLOR),
                    template="plotly_dark" if st.session_state.theme == 'dark' else "plotly_white",
                    height=450,
                    paper_bgcolor=BG_COLOR,
                    plot_bgcolor=CARD_COLOR,
                    font=dict(color=TEXT_COLOR, size=12)
                )
                st.plotly_chart(fig, use_container_width=True)

        with st.expander("📊 Общий рейтинг навыков", expanded=False):
            results_us = calc_us.analyze_all_skills(SkillExtractor().skills_dict)
            st.dataframe(
                results_us[[
                    'skill', 'decay_index', 'classification',
                    'salary_growth_rate', 'demand_velocity', 'matched_rows', 'eligible_years', 'reason'
                ]].sort_values('decay_index', ascending=False),
                use_container_width=True,
                hide_index=True
            )

with tab_ru:
    st.header("🇷🇺 Российский рынок IT (hh.ru API)")


    @st.cache_resource
    def load_ru_analyzer(file_version):
        return HHAnalyzer()


    @st.cache_resource
    def load_api_client():
        return HHApiClient()


    hh_analyzer = load_ru_analyzer(file_version(PROJECT_ROOT / "data/results/skill_decay_results.csv"))
    api_client = load_api_client()

    query_ru = st.text_input(
        "Введите профессию или навык:",
        placeholder="Python разработчик, Data Scientist, DevOps..."
    )

    hh_areas = {"Россия": "113", "Москва": "1", "Санкт-Петербург": "2"}
    region = st.selectbox("Регион поиска hh.ru", list(hh_areas), key="hh_region")

    if st.button("🔍 Анализировать профессию", type="primary") and query_ru:
        with st.spinner("Загружаем страницы hh.ru. Для широкой выдачи это может занять время…"):
            vacancies_data = api_client.search_vacancies(query_ru, area=hh_areas[region])
            result = hh_analyzer.analyze_profession_with_verdict(vacancies_data, query_ru)

        if "error" in result:
            st.error(result["error"])
        else:
            st.subheader(f"Результаты анализа: «{result['query']}»")
            st.caption(f"Регион: {region}. Показанные доли относятся к обработанной выдаче.")

            if vacancies_data.get("partial_reason"):
                if vacancies_data["partial_reason"] == "rate_limit":
                    retry_after = vacancies_data.get("retry_after")
                    reason = "hh.ru ограничил частоту запросов."
                    if retry_after:
                        reason += f" Повтор возможен через {retry_after} сек."
                else:
                    reason = vacancies_data["partial_message"]
                st.warning(f"Показана только полученная часть выдачи. {reason}")
            if vacancies_data.get("truncated_by_api"):
                st.info(f"Глубина поиска hh.ru ограничена {vacancies_data['result_limit']} вакансиями на запрос.")
            if vacancies_data.get("from_cache"):
                st.caption("Показан недавно полученный результат без нового обращения к hh.ru.")

            st.caption(
                f"Обработано вакансий: {result['processed_count']}. "
                f"Навыки найдены в {result['vacancies_with_skills']} из них."
            )
            st.metric("Найдено вакансий", result['total_found'])
            st.metric("Медианная оценка зарплаты (только рубли)",
                      f"{result['median_salary']:,} ₽"
                      if result['median_salary'] else "Не указана")
            st.caption(f"В расчёте зарплаты: {result['salary_sample_size']} вакансий.")

            st.markdown("---")

            if result['top_skills']:
                st.subheader("📊 Навыки в обработанных вакансиях")

                skills_df = pd.DataFrame(result['top_skills'])


                skills_df = skills_df.rename(columns={'Decay Index': 'Исторический DI (опрос)'})
                st.caption("Исторический DI для отдельных навыков приведён справочно. "
                           "Он не оценивает динамику российского рынка.")

                st.dataframe(skills_df, use_container_width=True, hide_index=True)

                fig_skills = go.Figure(data=[go.Bar(
                    x=skills_df['Упоминаний'].values,
                    y=skills_df['Навык'].values,
                    orientation='h',
                    marker_color=ACCENT_COLOR
                )])
                fig_skills.update_layout(
                    title="Частота упоминания навыков в вакансиях",
                    xaxis_title="Количество упоминаний",
                    template="plotly_dark" if st.session_state.theme == 'dark' else "plotly_white",
                    height=400,
                    paper_bgcolor=BG_COLOR,
                    plot_bgcolor=CARD_COLOR,
                    font=dict(color=TEXT_COLOR, size=12)
                )
                st.plotly_chart(fig_skills, use_container_width=True)

            else:
                st.info("В доступном тексте вакансий навыки не найдены. Попробуйте другой запрос.")

            if result['experience_distribution']:
                st.subheader("📈 Требуемый опыт работы")
                fig_exp = go.Figure(data=[go.Pie(
                    labels=list(result['experience_distribution'].keys()),
                    values=list(result['experience_distribution'].values()),
                    marker=dict(colors=[RISING_COLOR, STABLE_COLOR, DECLINING_COLOR, OBSOLETE_COLOR]),
                    textfont=dict(color=TEXT_COLOR, size=14, weight='bold')
                )])
                fig_exp.update_layout(
                    title="Распределение вакансий по опыту",
                    template="plotly_dark" if st.session_state.theme == 'dark' else "plotly_white",
                    height=400,
                    paper_bgcolor=BG_COLOR,
                    plot_bgcolor=CARD_COLOR,
                    font=dict(color=TEXT_COLOR, size=14),
                    legend=dict(font=dict(color=TEXT_COLOR, size=12))
                )
                st.plotly_chart(fig_exp, use_container_width=True)

            st.subheader("💼 Актуальные вакансии")
            if result['vacancies']:
                df_vac = pd.DataFrame(result['vacancies'])
                st.dataframe(
                    df_vac, use_container_width=True, hide_index=True,
                    column_config={"Ссылка": st.column_config.LinkColumn("Вакансия", display_text="Открыть")},
                )