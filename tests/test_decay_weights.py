# =============================================================================
# Модуль: tests/test_decay_weights.py
# Назначение: Сверка формулы Decay Index с таблицей и весами сайта.
# Входные данные: Прогноз и индексы из ML/data.
# Выходные данные: Результат проверки расчёта.
# Зависимости: pandas, pytest, ML.loyalty_index, dashboard.services.profession
# Версия: 0.9
# =============================================================================
import pandas as pd
from dashboard.services.profession import FILE, WEIGHTS
from ML.loyalty_index import main


def test_decay_weights(tmp_path):
    assert WEIGHTS == (0.15, 0.55, 0.30)
    keys = ["category", "skill"]
    saved = pd.read_csv(FILE).set_index(keys).sort_index()
    result = main(output_dir=tmp_path).set_index(keys).sort_index()
    pd.testing.assert_series_equal(saved.decay_index, result.decay_index)
    fields = ["adoption_index", "momentum_index", "loyalty_index"]
    expected = (100 - result[fields]) @ list(WEIGHTS)
    assert expected.notna().any()
    assert expected.isna().equals(result.decay_index.isna())
    assert (expected - result.decay_index).abs().max() <= 0.005001
