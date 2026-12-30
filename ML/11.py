# =============================================================================
# Модуль: ML/11.py
# Назначение: Обучает модель CatBoost, оценивает прогноз на отложенных данных и рассчитывает динамику технологий на 2027 год.
# Входные данные: Годовые таблицы Stack Overflow Developer Survey за 2020–2026 годы.
# Выходные данные: Прогнозы, метрики эксперимента и файл обученной модели в каталоге ML.
# Зависимости: pandas, NumPy, CatBoost, scikit-learn и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

import csv
import json
import shutil
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor

from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
)

# ========================================
# SKILL DECAY MONITOR
# ADAPTIVE WEIGHTED ML
#
# ONE CATBOOST REGRESSOR
# TRAIN: 2020-2025
# TEST:  2026
# FINAL FORECAST: 2027
# ========================================

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
OUT = ROOT / "data"

OUT.mkdir(parents=True, exist_ok=True)

YEARS = range(2020, 2027)

HALF_LIFE_YEARS = 16.0
MIN_MENTIONS = 20
STATUS_LIMIT = 0.10

CLASSES = [
    "DECLINING",
    "STABLE",
    "RISING",
]

ALIASES = {
    "React.js": "React",
    "Vue.js": "Vue",
    "AWS": "Amazon Web Services (AWS)",
    "Google Cloud Platform": "Google Cloud",
}

INVALID = {
    "",
    "NA",
    "N/A",
    "NAN",
    "NULL",
}

NON_SKILLS = {
    "Other",
    "Other (please specify)",
    "Other, please specify",
    "None",
    "None of these",
    "None of the above",
}

csv.field_size_limit(10_000_000)

CATEGORIES = {
    "Languages": (
        [
            "LanguageHaveWorkedWith",
            "LanguagesHaveWorkedWith",
            "LanguageWorkedWith",
        ],
        [
            "LanguageWantToWorkWith",
            "LanguagesWantToWorkWith",
            "LanguageDesireNextYear",
        ],
    ),
    "Databases": (
        [
            "DatabaseHaveWorkedWith",
            "DatabasesHaveWorkedWith",
            "DatabaseWorkedWith",
        ],
        [
            "DatabaseWantToWorkWith",
            "DatabasesWantToWorkWith",
            "DatabaseDesireNextYear",
        ],
    ),
    "Web": (
        [
            "WebframeHaveWorkedWith",
            "WebFrameworkHaveWorkedWith",
            "WebframeworkHaveWorkedWith",
            "WebframeWorkedWith",
        ],
        [
            "WebframeWantToWorkWith",
            "WebFrameworkWantToWorkWith",
            "WebframeworkWantToWorkWith",
            "WebframeDesireNextYear",
        ],
    ),
    "Platforms": (
        [
            "PlatformHaveWorkedWith",
            "PlatformsHaveWorkedWith",
            "CloudPlatHaveWorkedWith",
            "PlatformWorkedWith",
        ],
        [
            "PlatformWantToWorkWith",
            "PlatformsWantToWorkWith",
            "CloudPlatWantToWorkWith",
            "PlatformDesireNextYear",
        ],
    ),
}

FEATURES = [
    "category",
    "adoption",
    "wanted",
    "loyalty",
    "new_interest",
    "want_gap",
    "log_mentions",
    "log_answered",
    "log_loyalty_n",
    "previous_growth",
]


# ========================================
# 1. DATA PROCESSING
# ========================================

def first_present(headers, options):
    return next(
        (c for c in options if c in headers),
        None,
    )


def parse_skills(raw):

    raw = (raw or "").strip()

    if raw.upper() in INVALID:
        return None

    result = set()

    for value in raw.split(";"):

        name = value.strip()
        name = ALIASES.get(name, name)

        if (
            name
            and name.upper() not in INVALID
            and name not in NON_SKILLS
        ):
            result.add(name)

    return result


def find_file(year):

    for suffix in ("txt", "csv"):

        path = RAW / f"{year}.{suffix}"

        if path.is_file():

            if path.stat().st_size < 1000:
                raise ValueError(
                    f"{path} похож на неполный Git LFS файл"
                )

            return path

    raise FileNotFoundError(
        f"Не найден ML/raw/{year}.txt"
    )


def read_year(year):

    totals = Counter()
    paired = Counter()

    used_count = Counter()
    desired_count = Counter()

    used_paired = Counter()
    loyal = Counter()
    new_want = Counter()

    path = find_file(year)

    with path.open(
        encoding="utf-8-sig",
        newline="",
        errors="replace",
    ) as f:

        reader = csv.DictReader(f)

        headers = reader.fieldnames or []

        matched = {}

        for category, (
            have_names,
            want_names,
        ) in CATEGORIES.items():

            have = first_present(
                headers,
                have_names,
            )

            if have:

                matched[category] = (
                    have,
                    first_present(
                        headers,
                        want_names,
                    ),
                )

        if not matched:
            raise ValueError(
                f"{year}: не найдены колонки технологий"
            )

        valid_flag = first_present(
            headers,
            [
                "valid_response",
                "ValidResponse",
                "validResponse",
            ],
        )

        num_rows = 0

        for row in reader:

            if valid_flag:

                flag = (
                    row.get(valid_flag) or ""
                ).strip().lower()

                if flag not in (
                    "1",
                    "true",
                    "yes",
                ):
                    continue

            num_rows += 1

            for category, (
                have_name,
                want_name,
            ) in matched.items():

                have = parse_skills(
                    row.get(have_name)
                )

                if have is None:
                    continue

                totals[category] += 1

                for skill in have:
                    used_count[
                        (category, skill)
                    ] += 1

                if not want_name:
                    continue

                want = parse_skills(
                    row.get(want_name)
                )

                if want is None:
                    continue

                paired[category] += 1

                for skill in want:
                    desired_count[
                        (category, skill)
                    ] += 1

                for skill in have:

                    key = (category, skill)

                    used_paired[key] += 1

                    if skill in want:
                        loyal[key] += 1

                for skill in want - have:
                    new_want[
                        (category, skill)
                    ] += 1

    result = {}

    for (
        category,
        skill,
    ), count in used_count.items():

        n = totals[category]
        both = paired[category]

        key = (category, skill)

        users_with_both = used_paired[key]

        nonusers_with_both = (
            both - users_with_both
        )

        result[key] = {
            "category": category,
            "skill": skill,

            "adoption": count / n,

            "wanted": (
                desired_count[key] / both
                if both >= 20
                else np.nan
            ),

            "loyalty": (
                loyal[key] / users_with_both
                if users_with_both >= 20
                else np.nan
            ),

            "new_interest": (
                new_want[key] / nonusers_with_both
                if nonusers_with_both >= 20
                else np.nan
            ),

            "mentions": count,
            "answered": n,
            "loyalty_n": users_with_both,
        }

    print(
        f"{year}: {num_rows:,} анкет, "
        f"{len(result)} технологий"
    )

    return result


# ========================================
# 2. STATUS AND FEATURES
# ========================================

def status(growth):

    if growth > STATUS_LIMIT:
        return "RISING"

    if growth < -STATUS_LIMIT:
        return "DECLINING"

    return "STABLE"


def make_features(info, previous=None):

    adoption = info["adoption"]
    wanted = info["wanted"]

    previous_growth = np.nan

    if previous is not None:

        old = previous["adoption"]

        if old > 0:
            previous_growth = (
                adoption / old - 1
            )

    return {
        "category": info["category"],
        "adoption": adoption,
        "wanted": wanted,
        "loyalty": info["loyalty"],
        "new_interest": info["new_interest"],

        "want_gap": (
            wanted - adoption
            if np.isfinite(wanted)
            else np.nan
        ),

        "log_mentions": np.log1p(
            info["mentions"]
        ),

        "log_answered": np.log1p(
            info["answered"]
        ),

        "log_loyalty_n": np.log1p(
            info["loyalty_n"]
        ),

        "previous_growth": previous_growth,
    }


# ========================================
# 3. TRAINING EXAMPLES
# ========================================

def create_samples(years, end_target_year):

    rows = []

    for target_year in range(
        2021,
        end_target_year + 1,
    ):

        previous = years.get(
            target_year - 2,
            {},
        )

        current = years[target_year - 1]
        future = years[target_year]

        for key, info in current.items():

            next_info = future.get(key)

            if next_info is None:
                continue

            if min(
                info["mentions"],
                next_info["mentions"],
            ) < MIN_MENTIONS:
                continue

            a0 = info["adoption"]
            a1 = next_info["adoption"]

            if a0 <= 0 or a1 <= 0:
                continue

            growth = a1 / a0 - 1

            item = make_features(
                info,
                previous.get(key),
            )

            item.update({
                "skill": key[1],
                "source_year": target_year - 1,
                "target_year": target_year,

                "actual_growth": growth,
                "actual_status": status(growth),

                # Устойчивая целевая
                # переменная для регрессии.
                "target_log_growth": np.log1p(
                    growth
                ),
            })

            rows.append(item)

    if not rows:
        raise ValueError(
            "Не удалось создать обучающие пары"
        )

    return pd.DataFrame(rows)


# ========================================
# 4. ONE CATBOOST MODEL
# ========================================


def build_model():
    return CatBoostRegressor(
        iterations=3000,
        depth=16,
        learning_rate=0.01,
        l2_leaf_reg=20,
        loss_function="Huber:delta=0.35",
        random_seed=42,
        verbose=100,
        allow_writing_files=False,
        thread_count=-1,
        task_type="CPU",
    )


def train_model(data):

    latest = int(
        data["target_year"].max()
    )

    # Старые годы получают
    # меньший вес.
    weights = 2.0 ** (
        -(
            latest
            - data["target_year"].to_numpy()
        ) / HALF_LIFE_YEARS
    )

    model = build_model()

    model.fit(
        data[FEATURES],

        data[
            "target_log_growth"
        ].clip(-1.5, 1.5),

        cat_features=["category"],

        sample_weight=weights,
    )

    print("\nВеса обучения:")

    for year in sorted(
        data["target_year"].unique()
    ):

        weight = 2 ** (
            -(
                latest - year
            ) / HALF_LIFE_YEARS
        )

        print(
            f"{year}: {weight:.3f}"
        )

    return model


def predict_growth(model, rows):

    log_growth = model.predict(
        rows[FEATURES]
    )

    return np.expm1(
        np.clip(
            log_growth,
            -2.0,
            2.0,
        )
    )


# ========================================
# 5. METRICS
# ========================================

def evaluate(
    actual,
    predicted,
    current_adoption,
):

    actual = np.asarray(
        actual,
        dtype=float,
    )

    predicted = np.asarray(
        predicted,
        dtype=float,
    )

    true_labels = [
        status(x) for x in actual
    ]

    pred_labels = [
        status(x) for x in predicted
    ]

    current_adoption = np.asarray(
        current_adoption,
        dtype=float,
    )

    true_share = (
        current_adoption * (1 + actual)
    )

    predicted_share = np.clip(
        current_adoption * (1 + predicted),
        0,
        1,
    )

    return {
        "n": len(actual),

        "accuracy": float(
            accuracy_score(
                true_labels,
                pred_labels,
            )
        ),

        "balanced_accuracy": float(
            balanced_accuracy_score(
                true_labels,
                pred_labels,
            )
        ),

        "macro_f1": float(
            f1_score(
                true_labels,
                pred_labels,
                labels=CLASSES,
                average="macro",
                zero_division=0,
            )
        ),

        "momentum_mae_pp": float(
            mean_absolute_error(
                actual,
                predicted,
            ) * 100
        ),

        "adoption_mae_pp": float(
            mean_absolute_error(
                true_share,
                predicted_share,
            ) * 100
        ),

        "actual_status_counts": dict(
            Counter(true_labels)
        ),

        "predicted_status_counts": dict(
            Counter(pred_labels)
        ),

        "confusion_labels": CLASSES,

        "confusion_matrix": confusion_matrix(
            true_labels,
            pred_labels,
            labels=CLASSES,
        ).tolist(),
    }


# ========================================
# 6. MAIN
# ========================================

def main():

    print("=" * 60)
    print("SKILL DECAY MONITOR")
    print("WEIGHTED CATBOOST")
    print("=" * 60)

    # Все исходные годы.
    years = {
        year: read_year(year)
        for year in YEARS
    }

    # Обучающие примеры
    # до проверки 2026.
    all_samples = create_samples(
        years,
        2026,
    )

    train = all_samples[
        all_samples["target_year"] <= 2025
    ].copy()

    test = all_samples[
        all_samples["target_year"] == 2026
    ].copy()

    if train.empty or test.empty:
        raise ValueError(
            "Пустая обучающая или тестовая выборка"
        )

    print(
        "\nОбучающих примеров:",
        len(train),
    )

    print(
        "Тестовых технологий:",
        len(test),
    )

    # ==================================
    # FIRST TRAINING
    # ==================================

    # 2026 НЕ используется
    # для обучения перед тестом.
    model = train_model(train)

    predicted = predict_growth(
        model,
        test,
    )

    actual = test[
        "actual_growth"
    ].to_numpy(dtype=float)

    test["predicted_growth"] = predicted

    test["predicted_status"] = [
        status(x)
        for x in predicted
    ]

    test.to_csv(
        OUT / "weighted_test_2026.csv",
        index=False,
        encoding="utf-8-sig",
    )

    # ==================================
    # BASELINES
    # ==================================

    baseline_zero = np.zeros(
        len(test)
    )

    baseline_last = test[
        "previous_growth"
    ].fillna(0).to_numpy(dtype=float)

    report = {
        "train_target_years": sorted(
            int(x)
            for x in train["target_year"].unique()
        ),

        "test_year": 2026,

        "train_samples": len(train),
        "test_samples": len(test),

        "weight_half_life_years": HALF_LIFE_YEARS,

        "catboost": evaluate(
            actual,
            predicted,
            test["adoption"],
        ),

        "baseline_no_change": evaluate(
            actual,
            baseline_zero,
            test["adoption"],
        ),

        "baseline_last_growth": evaluate(
            actual,
            baseline_last,
            test["adoption"],
        ),

        "note": (
            "2026 уже использовался в прежних "
            "экспериментах. Это диагностический "
            "тест, а не полностью независимая "
            "финальная проверка."
        ),
    }

    (
        ROOT / "weighted_metrics_2026.json"
    ).write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\nПРОВЕРКА НА 2026 ГОДЕ")

    for name in (
        "catboost",
        "baseline_no_change",
        "baseline_last_growth",
    ):

        r = report[name]

        print(
            f"\n{name}"
        )

        print(
            f"Accuracy: {r['accuracy']:.1%}"
        )

        print(
            f"Macro-F1: {r['macro_f1']:.3f}"
        )

        print(
            f"Momentum MAE: "
            f"{r['momentum_mae_pp']:.2f} п.п."
        )

        print(
            "Статусы:",
            r["predicted_status_counts"],
        )

    # ==================================
    # FINAL TRAINING
    # ==================================

    # Теперь 2026 год можно
    # использовать как известный
    # исторический результат
    # для прогноза 2027.
    print(
        "\nФИНАЛЬНОЕ ОБУЧЕНИЕ "
        "С УЧЁТОМ 2026"
    )

    final_model = train_model(
        all_samples
    )

    # ==================================
    # FORECAST 2027
    # ==================================

    future_rows = []

    for key, info in years[2026].items():

        if info["mentions"] < MIN_MENTIONS:
            continue

        row = make_features(
            info,
            years[2025].get(key),
        )

        row["skill"] = key[1]

        future_rows.append(row)

    if not future_rows:
        raise ValueError(
            "Нет данных для прогноза 2027"
        )

    forecast = pd.DataFrame(
        future_rows
    )

    future_growth = predict_growth(
        final_model,
        forecast,
    )

    forecast["predicted_growth"] = (
        future_growth
    )

    forecast["predicted_status"] = [
        status(x)
        for x in future_growth
    ]

    forecast["predicted_adoption"] = (
        forecast["adoption"]
        * (1 + future_growth)
    ).clip(0, 1)

    # Сохраняем старый прогноз,
    # прежде чем заменить его.
    old_forecast = (
        OUT / "forecast_2027.csv"
    )

    if old_forecast.exists():

        backup = (
            OUT / "forecast_2027_before_weighting.csv"
        )

        if not backup.exists():
            shutil.copy2(
                old_forecast,
                backup,
            )

            print(
                "Старый прогноз сохранён:",
                backup,
            )

    forecast.to_csv(
        old_forecast,
        index=False,
        encoding="utf-8-sig",
    )

    final_model.save_model(
        str(
            ROOT / "sdm_weighted_2027.cbm"
        )
    )

    print("\nГОТОВО!")

    print(
        "Прогноз 2027:",
        len(forecast),
        "технологий",
    )

    print(
        "Статусы:",
        dict(
            Counter(
                forecast["predicted_status"]
            )
        ),
    )

    print("\nСозданы файлы:")
    print("ML/weighted_metrics_2026.json")
    print("ML/data/weighted_test_2026.csv")
    print("ML/data/forecast_2027.csv")
    print("ML/sdm_weighted_2027.cbm")


if __name__ == "__main__":
    main()
