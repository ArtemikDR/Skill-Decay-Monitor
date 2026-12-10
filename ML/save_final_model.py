# =============================================================================
# Модуль: ML/save_final_model.py
# Назначение: Повторно обучает итоговую модель на подготовленных данных и сохраняет отдельный файл модели.
# Входные данные: Годовые данные Stack Overflow и функции подготовки из ML/11.py.
# Выходные данные: Файл модели sdm_retrained_2027.cbm в каталоге ML.
# Зависимости: NumPy, CatBoost, модуль runpy и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from pathlib import Path
import runpy

import numpy as np
from catboost import CatBoostRegressor

ROOT = Path(__file__).resolve().parent

# Используем готовую обработку данных из 11.py.
# Его main() запускаться не будет.
pipeline = runpy.run_path(str(ROOT / "11.py"))

read_year = pipeline["read_year"]
create_samples = pipeline["create_samples"]
FEATURES = pipeline["FEATURES"]

HALF_LIFE_YEARS = 16.0

# Загружаем историю.
years = {
    year: read_year(year)
    for year in range(2020, 2027)
}

# Все известные переходы до 2026.
train = create_samples(years, 2026)

latest = int(train["target_year"].max())

weights = 2 ** (
    -(latest - train["target_year"].to_numpy())
    / HALF_LIFE_YEARS
)

print("Обучающих примеров:", len(train))

# Более компактная модель:
# задача — получить исправный файл .cbm.
model = CatBoostRegressor(
    iterations=800,
    depth=8,
    learning_rate=0.025,
    l2_leaf_reg=20,
    loss_function="Huber:delta=0.35",
    random_seed=42,
    verbose=100,
    thread_count=4,
    task_type="CPU",
    allow_writing_files=False,
)

model.fit(
    train[FEATURES],
    train["target_log_growth"].clip(-1.5, 1.5),
    cat_features=["category"],
    sample_weight=weights,
)

# Сохраняем отдельно, не перезаписывая
# результаты предыдущего эксперимента.
output = ROOT / "sdm_retrained_2027.cbm"
temporary = ROOT / "sdm_retrained_2027.tmp.cbm"

model.save_model(str(temporary))

if temporary.stat().st_size == 0:
    raise RuntimeError("Файл модели пустой!")

# Проверяем, что модель можно загрузить.
loaded = CatBoostRegressor()
loaded.load_model(str(temporary))

original = model.predict(train[FEATURES].head(5))
restored = loaded.predict(train[FEATURES].head(5))

np.testing.assert_allclose(
    original,
    restored,
    rtol=1e-6,
    atol=1e-6,
)

temporary.replace(output)

print("\nМОДЕЛЬ УСПЕШНО СОХРАНЕНА!")
print("Файл:", output)
print("Размер:", output.stat().st_size, "байт")
print("Проверка загрузки пройдена.")
