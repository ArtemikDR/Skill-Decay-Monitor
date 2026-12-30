# =============================================================================
# Модуль: ML/FINALE.py
# Назначение: Проводит обучение и проверку модели, анализ ошибок и построение прогноза распространённости технологий.
# Входные данные: Годовые таблицы Stack Overflow Developer Survey и параметры эксперимента.
# Выходные данные: Прогнозы, обучающие и тестовые выборки, метрики и файл модели в каталоге ML.
# Зависимости: pandas, NumPy, CatBoost, scikit-learn и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

import csv
import json
from pathlib import Path
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from catboost import CatBoostRegressor
from sklearn.model_selection import (
    KFold,
    StratifiedKFold,
)
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    mean_absolute_error,
    confusion_matrix,
)

# ==========================================
# SKILL DECAY MONITOR
# FINAL ML EXPERIMENT
#
# TRAIN: 2024 -> 2025
# TEST:  2025 -> 2026
# FORECAST: 2026 -> 2027
#
# ONE FINAL CATBOOST REGRESSOR
# ==========================================

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
OUT = ROOT / "data"

OUT.mkdir(parents=True, exist_ok=True)

MIN_MENTIONS = 20

UP_THRESHOLD = 0.10
DOWN_THRESHOLD = -0.10

LABELS = [
    "DECLINING",
    "STABLE",
    "RISING",
]

MISSING = {
    "",
    "NA",
    "N/A",
    "NULL",
    "NAN",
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
            "WebframeWorkedWith",
        ],
        [
            "WebframeWantToWorkWith",
            "WebFrameworkWantToWorkWith",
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

ALIASES = {
    "React.js": "React",
    "Vue.js": "Vue",
    "AWS": "Amazon Web Services (AWS)",
    "Google Cloud Platform": "Google Cloud",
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
]


# ==========================================
# 1. BASIC FUNCTIONS
# ==========================================

def normalize(name):
    name = name.strip()
    return ALIASES.get(name, name)


def split_skills(value):
    value = (value or "").strip()

    if value.upper() in MISSING:
        return set()

    return {
        normalize(x)
        for x in value.split(";")
        if x.strip()
        and x.strip().upper() not in MISSING
    }


def find_column(headers, candidates):
    for candidate in candidates:
        if candidate in headers:
            return candidate

    return None


def find_file(year):
    for suffix in ("txt", "csv"):
        path = RAW / f"{year}.{suffix}"

        if path.exists():
            if path.stat().st_size < 1000:
                raise ValueError(
                    f"{path} слишком маленький"
                )
            return path

    raise FileNotFoundError(
        f"Не найден ML/raw/{year}.txt"
    )


def status(g):
    if g > UP_THRESHOLD:
        return "RISING"

    if g < DOWN_THRESHOLD:
        return "DECLINING"

    return "STABLE"


def log_to_growth(values):
    values = np.asarray(values, dtype=float)

    return np.expm1(
        np.clip(values, -2.0, 2.0)
    )


# ==========================================
# 2. REAL SURVEY DATA
# ==========================================

def read_survey(year):

    path = find_file(year)

    print(
        f"\nЗагружаем {year}: {path.name}",
        flush=True,
    )

    totals = Counter()
    mentions = defaultdict(Counter)

    want_totals = Counter()
    wants = defaultdict(Counter)

    loyalty_yes = defaultdict(Counter)
    loyalty_den = defaultdict(Counter)

    new_interest = defaultdict(Counter)

    rows_count = 0

    with path.open(
        "r",
        encoding="utf-8-sig",
        errors="replace",
        newline="",
    ) as f:

        reader = csv.DictReader(f)

        headers = reader.fieldnames or []

        columns = {}

        for category, (have_names, want_names) in CATEGORIES.items():

            have_col = find_column(
                headers,
                have_names,
            )

            want_col = find_column(
                headers,
                want_names,
            )

            if have_col:
                columns[category] = (
                    have_col,
                    want_col,
                )

        if not columns:
            raise RuntimeError(
                f"Нет нужных колонок за {year}"
            )

        print(
            "Категории:",
            list(columns),
        )

        for row in reader:

            rows_count += 1

            for category, (have_col, want_col) in columns.items():

                have_raw = (
                    row.get(have_col) or ""
                ).strip()

                # ВАЖНО:
                # NA не является ответом.
                if have_raw.upper() in MISSING:
                    continue

                have = split_skills(have_raw)

                if not have:
                    continue

                totals[category] += 1

                for skill in have:
                    mentions[category][skill] += 1

                if not want_col:
                    continue

                want_raw = (
                    row.get(want_col) or ""
                ).strip()

                if want_raw.upper() in MISSING:
                    continue

                want = split_skills(want_raw)

                want_totals[category] += 1

                for skill in want:
                    wants[category][skill] += 1

                for skill in have:

                    loyalty_den[category][skill] += 1

                    if skill in want:
                        loyalty_yes[category][skill] += 1

                for skill in want - have:
                    new_interest[category][skill] += 1

    annual = {}

    for category, skill_counts in mentions.items():

        answered = totals[category]
        wanted_answered = want_totals[category]

        for skill, count in skill_counts.items():

            adoption = count / answered

            wanted = (
                wants[category][skill]
                / wanted_answered
                if wanted_answered
                else np.nan
            )

            interest = (
                new_interest[category][skill]
                / wanted_answered
                if wanted_answered
                else np.nan
            )

            loy_n = loyalty_den[category][skill]

            loyalty = (
                loyalty_yes[category][skill] / loy_n
                if loy_n >= MIN_MENTIONS
                else np.nan
            )

            annual[(category, skill)] = {
                "category": category,
                "skill": skill,
                "adoption": adoption,
                "wanted": wanted,
                "loyalty": loyalty,
                "new_interest": interest,
                "mentions": count,
                "answered": answered,
                "loyalty_n": loy_n,
            }

    print(
        "Анкет:",
        rows_count,
    )

    print(
        "Технологий:",
        len(annual),
    )

    return annual


# ==========================================
# 3. FEATURES
# ==========================================

def make_features(r):

    adoption = r["adoption"]
    wanted = r["wanted"]

    return {
        "category": r["category"],
        "adoption": adoption,
        "wanted": wanted,
        "loyalty": r["loyalty"],
        "new_interest": r["new_interest"],
        "want_gap": (
            wanted - adoption
            if np.isfinite(wanted)
            else np.nan
        ),
        "log_mentions": np.log1p(
            r["mentions"]
        ),
        "log_answered": np.log1p(
            r["answered"]
        ),
        "log_loyalty_n": np.log1p(
            r["loyalty_n"]
        ),
    }


def create_pairs(current, future):

    rows = []

    for key, old in current.items():

        if key not in future:
            continue

        new = future[key]

        if old["mentions"] < MIN_MENTIONS:
            continue

        if new["mentions"] < MIN_MENTIONS:
            continue

        a0 = old["adoption"]
        a1 = new["adoption"]

        if a0 <= 0 or a1 <= 0:
            continue

        growth = a1 / a0 - 1
        log_growth = np.log(a1 / a0)

        r = make_features(old)

        r.update({
            "skill": old["skill"],
            "actual_growth": growth,
            "actual_log_growth": log_growth,
            "actual_status": status(growth),
            "adoption_next": a1,
        })

        rows.append(r)

    return pd.DataFrame(rows)


# ==========================================
# 4. BALANCING RISING / STABLE / DECLINING
# ==========================================

def make_weights(labels):

    labels = list(labels)

    counts = Counter(labels)

    n = len(labels)
    classes = len(counts)

    weights = []

    for label in labels:

        count = counts[label]

        # Повышаем вес редких классов,
        # но не бесконечно.
        weight = np.sqrt(
            n / (classes * count)
        )

        weight = np.clip(
            weight,
            0.5,
            4.0,
        )

        weights.append(weight)

    weights = np.asarray(
        weights,
        dtype=float,
    )

    return weights / weights.mean()


# ==========================================
# 5. ONE CATBOOST MODEL
# ==========================================

def build_model(seed=42):

    return CatBoostRegressor(
        iterations=450,
        depth=3,
        learning_rate=0.035,
        l2_leaf_reg=12,
        loss_function="Huber:delta=0.35",
        random_seed=seed,
        verbose=False,
        allow_writing_files=False,
        thread_count=-1,
    )


# ==========================================
# 6. CROSS-VALIDATION ON TRAINING DATA
# ==========================================

def out_of_fold_predictions(train):

    labels = train[
        "actual_status"
    ].to_numpy()

    counts = Counter(labels)

    min_count = min(counts.values())

    if len(counts) >= 2 and min_count >= 2:

        folds = min(5, min_count)

        splitter = StratifiedKFold(
            n_splits=folds,
            shuffle=True,
            random_state=42,
        )

        split_iterator = splitter.split(
            train[FEATURES],
            labels,
        )

    else:

        splitter = KFold(
            n_splits=4,
            shuffle=True,
            random_state=42,
        )

        split_iterator = splitter.split(train)

    predictions = np.full(
        len(train),
        np.nan,
    )

    for fold, (train_idx, val_idx) in enumerate(
        split_iterator,
        start=1,
    ):

        part = train.iloc[train_idx]
        validation = train.iloc[val_idx]

        model = build_model(
            seed=42 + fold
        )

        model.fit(
            part[FEATURES],
            part["actual_log_growth"].clip(
                -1.5,
                1.5,
            ),
            cat_features=["category"],
            sample_weight=make_weights(
                part["actual_status"]
            ),
        )

        predictions[val_idx] = model.predict(
            validation[FEATURES]
        )

    if not np.isfinite(predictions).all():
        raise RuntimeError(
            "Не все OOF-прогнозы получены"
        )

    return predictions


# ==========================================
# 7. CALIBRATION
#
# Only 2024 -> 2025 OOF.
# NO 2026 ANSWERS!
# ==========================================

def calibrate(train, oof):

    actual = train[
        "actual_growth"
    ].to_numpy()

    true_labels = [
        status(v) for v in actual
    ]

    best_shift = 0.0
    best_score = -1.0

    for shift in np.linspace(
        -0.35,
        0.35,
        71,
    ):

        growth = log_to_growth(
            oof + shift
        )

        predicted_labels = [
            status(v) for v in growth
        ]

        ba = balanced_accuracy_score(
            true_labels,
            predicted_labels,
        )

        f1 = f1_score(
            true_labels,
            predicted_labels,
            labels=LABELS,
            average="macro",
            zero_division=0,
        )

        # Оптимизация по обучающей
        # кросс-валидации, а не по 2026.
        score = (
            0.5 * ba
            + 0.5 * f1
            - 0.04 * abs(shift)
        )

        if score > best_score:
            best_score = score
            best_shift = float(shift)

    print(
        "\nКалибровка Momentum:",
        round(best_shift, 4),
    )

    return best_shift


# ==========================================
# 8. METRICS
# ==========================================

def evaluate(actual, predicted):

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

    declining_total = sum(
        x == "DECLINING"
        for x in true_labels
    )

    declining_correct = sum(
        t == "DECLINING"
        and p == "DECLINING"
        for t, p in zip(
            true_labels,
            pred_labels,
        )
    )

    return {
        "n": int(len(actual)),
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
                labels=LABELS,
                average="macro",
                zero_division=0,
            )
        ),
        "growth_mae_pp": float(
            mean_absolute_error(
                actual,
                predicted,
            ) * 100
        ),
        "declining_recall": (
            declining_correct / declining_total
            if declining_total
            else None
        ),
        "actual_counts": dict(
            Counter(true_labels)
        ),
        "predicted_counts": dict(
            Counter(pred_labels)
        ),
        "confusion_matrix": confusion_matrix(
            true_labels,
            pred_labels,
            labels=LABELS,
        ).tolist(),
        "confusion_labels": LABELS,
    }


# ==========================================
# 9. ADDITIONAL STATUS AUDIT
#
# Checks ALL predicted RISING
# and unusually frequent classes.
#
# IMPORTANT:
# Does not change model predictions
# using 2026 answers.
# ==========================================

def audit_predictions(frame, previous=None):

    result = frame.copy()

    counts = Counter(
        result["predicted_status"]
    )

    total = len(result)

    dominant = {
        label
        for label, count in counts.items()
        if count / total > 0.55
    }

    flags_column = []
    review_column = []

    for row in result.itertuples():

        flags = []

        growth = float(
            row.predicted_growth
        )

        # Проверяем все RISING.
        if row.predicted_status == "RISING":

            if growth <= 0.15:
                flags.append(
                    "Рост близок к порогу"
                )

            if (
                np.isfinite(row.wanted)
                and row.wanted
                < row.adoption - 0.02
            ):
                flags.append(
                    "Интерес ниже Adoption"
                )

            if (
                np.isfinite(row.loyalty)
                and row.loyalty < 0.50
            ):
                flags.append(
                    "Низкая Loyalty"
                )

        # Для статусов, которых
        # модель выдаёт слишком много,
        # добавляем отдельную проверку.
        if row.predicted_status in dominant:
            flags.append(
                "Избыточно частый статус"
            )

        # Дополнительная проверка
        # прошлогоднего тренда, если
        # доступен предыдущий год.
        if previous is not None:

            key = (
                row.category,
                row.skill,
            )

            if key in previous:

                old = previous[key]["adoption"]

                if old > 0:

                    last_growth = (
                        row.adoption / old - 1
                    )

                    if (
                        row.predicted_status == "RISING"
                        and last_growth < -0.10
                    ):
                        flags.append(
                            "Прошлый тренд падающий"
                        )

        flags_column.append(
            "; ".join(flags)
        )

        review_column.append(
            len(flags) >= 2
        )

    result["audit_flags"] = flags_column
    result["needs_review"] = review_column

    return result


# ==========================================
# 10. SAVE AND PRINT
# ==========================================

def print_metrics(name, m):

    print("\n" + name)
    print("-" * 45)

    print(
        "Accuracy:",
        f"{m['accuracy'] * 100:.2f}%",
    )

    print(
        "Balanced Accuracy:",
        f"{m['balanced_accuracy'] * 100:.2f}%",
    )

    print(
        "Macro-F1:",
        f"{m['macro_f1']:.4f}",
    )

    print(
        "Momentum MAE:",
        f"{m['growth_mae_pp']:.2f} п.п.",
    )

    print(
        "Реальные статусы:",
        m["actual_counts"],
    )

    print(
        "Предсказанные статусы:",
        m["predicted_counts"],
    )

    print(
        "Recall DECLINING:",
        m["declining_recall"],
    )


# ==========================================
# 11. MAIN
# ==========================================

def main():

    print("=" * 60)
    print("SKILL DECAY MONITOR")
    print("FINAL BALANCED EXPERIMENT")
    print("=" * 60)

    # ----------------------------------
    # LOAD
    # ----------------------------------

    data24 = read_survey(2024)
    data25 = read_survey(2025)

    # ----------------------------------
    # TRAINING DATA
    # ----------------------------------

    train = create_pairs(
        data24,
        data25,
    )

    if len(train) < 20:
        raise RuntimeError(
            "Слишком мало обучающих пар"
        )

    print(
        "\nОбучающих технологий:",
        len(train),
    )

    print(
        "Классы обучения:",
        train["actual_status"]
        .value_counts()
        .to_dict(),
    )

    # ----------------------------------
    # OOF: TRAINING YEARS ONLY
    # ----------------------------------

    print(
        "\nПроверяем качество "
        "внутри обучающей выборки..."
    )

    oof = out_of_fold_predictions(train)

    shift = calibrate(
        train,
        oof,
    )

    # ----------------------------------
    # ONE FINAL MODEL
    # ----------------------------------

    print(
        "\nОбучаем итоговую CatBoost..."
    )

    model = build_model()

    model.fit(
        train[FEATURES],
        train[
            "actual_log_growth"
        ].clip(-1.5, 1.5),
        cat_features=["category"],
        sample_weight=make_weights(
            train["actual_status"]
        ),
    )

    model.save_model(
        str(
            ROOT / "sdm_balanced_model.cbm"
        )
    )

    print("Модель сохранена.")

    # ----------------------------------
    # 2026 TEST
    # ----------------------------------

    data26 = read_survey(2026)

    test = create_pairs(
        data25,
        data26,
    )

    if test.empty:
        raise RuntimeError(
            "Нет тестовых технологий 2026"
        )

    predicted_log = model.predict(
        test[FEATURES]
    )

    predicted = log_to_growth(
        predicted_log + shift
    )

    actual = test[
        "actual_growth"
    ].to_numpy(dtype=float)

    test["predicted_growth"] = predicted

    test["predicted_status"] = [
        status(x)
        for x in predicted
    ]

    test["predicted_adoption"] = (
        test["adoption"]
        * (1 + predicted)
    ).clip(0, 1)

    # ----------------------------------
    # SECOND PASS:
    # CHECK ALL RISING AND DOMINANT
    # STATUSES
    # ----------------------------------

    test = audit_predictions(
        test,
        previous=data24,
    )

    # ----------------------------------
    # BASELINES
    # ----------------------------------

    zero_baseline = np.zeros(
        len(test)
    )

    last_baseline = []

    for row in test.itertuples():

        key = (
            row.category,
            row.skill,
        )

        if key in data24:

            old = data24[key]["adoption"]
            now = data25[key]["adoption"]

            g = (
                now / old - 1
                if old > 0
                else 0
            )

        else:
            g = 0

        last_baseline.append(g)

    last_baseline = np.asarray(
        last_baseline,
        dtype=float,
    )

    # ----------------------------------
    # METRICS
    # ----------------------------------

    results = {
        "model": "ONE CatBoostRegressor",
        "training": "2024 -> 2025",
        "testing": "2025 -> 2026",
        "training_samples": int(len(train)),
        "testing_samples": int(len(test)),
        "calibration_shift_log": shift,

        "catboost": evaluate(
            actual,
            predicted,
        ),

        "baseline_no_change": evaluate(
            actual,
            zero_baseline,
        ),

        "baseline_last_growth": evaluate(
            actual,
            last_baseline,
        ),

        "audit": {
            "review_rows": int(
                test["needs_review"].sum()
            ),
            "all_rising_checked": int(
                (
                    test["predicted_status"]
                    == "RISING"
                ).sum()
            ),
        },

        "limitations": [
            "One year-to-year training transition.",
            "Calibration uses 2024-2025 OOF only.",
            "2026 targets are excluded from fitting.",
            "2026 has been used in prior diagnostics.",
            "Audit flags do not overwrite predictions.",
            "Survey year comparability is not guaranteed.",
        ],
    }

    # ----------------------------------
    # FINAL 2027 FORECAST
    # ----------------------------------

    future_rows = []

    for key, r in data26.items():

        if r["mentions"] < MIN_MENTIONS:
            continue

        item = make_features(r)

        item["skill"] = r["skill"]

        future_rows.append(item)

    forecast27 = pd.DataFrame(
        future_rows
    )

    if not forecast27.empty:

        future_log = model.predict(
            forecast27[FEATURES]
        )

        future_growth = log_to_growth(
            future_log + shift
        )

        forecast27["predicted_growth"] = (
            future_growth
        )

        forecast27["predicted_status"] = [
            status(x)
            for x in future_growth
        ]

        forecast27["predicted_adoption"] = (
            forecast27["adoption"]
            * (1 + future_growth)
        ).clip(0, 1)

        forecast27 = audit_predictions(
            forecast27,
            previous=data25,
        )

        forecast27.to_csv(
            OUT / "forecast_2027.csv",
            index=False,
            encoding="utf-8-sig",
        )

    # ----------------------------------
    # OUTPUT
    # ----------------------------------

    train.to_csv(
        OUT / "final_train_2025.csv",
        index=False,
        encoding="utf-8-sig",
    )

    test.to_csv(
        OUT / "final_test_2026.csv",
        index=False,
        encoding="utf-8-sig",
    )

    # Отдельная таблица перепроверки
    # всех предсказанных растущих навыков.
    rising_audit = test[
        test["predicted_status"] == "RISING"
    ].copy()

    rising_audit.to_csv(
        OUT / "rising_audit_2026.csv",
        index=False,
        encoding="utf-8-sig",
    )

    (
        ROOT / "final_metrics_2026.json"
    ).write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 60)
    print("ИТОГОВЫЕ РЕЗУЛЬТАТЫ")
    print("=" * 60)

    for name in (
        "catboost",
        "baseline_no_change",
        "baseline_last_growth",
    ):

        print_metrics(
            name,
            results[name],
        )

    falling = results[
        "catboost"
    ]["predicted_counts"].get(
        "DECLINING",
        0,
    )

    print("\nПРЕДСКАЗАНО ПАДЕНИЙ:", falling)

    if falling == 0:

        print(
            "\nВНИМАНИЕ: модель всё ещё "
            "не прогнозирует падения."
        )

        print(
            "Подменять прогнозы ради "
            "ненулевого количества нельзя."
        )

    print(
        "\nПерепроверено RISING:",
        results["audit"]["all_rising_checked"],
    )

    print(
        "Помечено для дополнительной проверки:",
        results["audit"]["review_rows"],
    )

    print("\nГОТОВО.")
    print("ML/final_metrics_2026.json")
    print("ML/data/final_test_2026.csv")
    print("ML/data/rising_audit_2026.csv")
    print("ML/data/forecast_2027.csv")
    print("ML/sdm_balanced_model.cbm")


if __name__ == "__main__":
    main()
