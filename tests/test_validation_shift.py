# =============================================================================
# Модуль: tests/test_validation_shift.py
# Назначение: Проверка категорий пропусков и временной изоляции сопоставления имён.
# Входные данные: Малые годовые таблицы и тестовый фрагмент схемы опроса.
# Выходные данные: Результаты pytest.
# Зависимости: pytest, pandas, scripts.validation_shift, requirements-ml.txt.
# Версия: 0.9
# =============================================================================
import pandas as pd
import pytest

pytest.importorskip("catboost")
pytest.importorskip("sklearn")

from scripts import validation_shift as shift


def platform(names: list[str]) -> dict:
    return {("Platforms", name): {"skill": name, "adoption": .2, "mentions": 20} for name in names}


def test_spelling_changes_are_distinct_from_scope_changes_and_absences() -> None:
    old = platform(["Gradle", "Pip", "Digital Ocean", "Docker", "IBM Cloud Or Watson", "OtherX", "Few"])
    new = platform(["Gradle", "pip", "DigitalOcean", "Docker / Docker Compose", "IBM Cloud", "Few", "npm"])
    new["Platforms", "Few"].update(mentions=19, adoption=.19)
    result = shift.breakdown("Platforms", old, new, {"_tools": {"npm"}}, {"_entry": {"otherx": 4}})
    assert result["matched"] == 1
    assert result["reasons"] == {"alias": 2, "scope_changed": 2, "absent": 1, "low_count": 1}
    assert result["lost"]["OtherX"]["exact_write_ins"] == 4
    assert result["from_previous_tools"] == ["npm"]
    assert result["classes"] == {"STABLE": 1}
    assert result["mentions_per_answer_common"] == [.2, .2]


def test_two_spellings_in_one_year_require_manual_review() -> None:
    with pytest.raises(ValueError, match="Two aliases"):
        shift.normalize(platform(["Pip", "pip"]))


def test_form_counts_respect_validity_routing_and_unique_write_ins(tmp_path) -> None:
    path = tmp_path / "wave.csv"
    path.write_text(
        "valid_response,LanguageChoice,LanguageHaveWorkedWith,LanguagesHaveEntry\n"
        "1,Yes,Python,Haskell;haskell\n"
        "1,No,Java,NA\n"
        "1,Yes,NA,NA\n"
        "0,Yes,Scala,Haskell\n", encoding="utf-8")
    info = shift.inspect_form(path, {"Languages": ("LanguageHaveWorkedWith", None)}, 3)["Languages"]
    assert info["answers"] == info["yes"] == 2
    assert info["yes_without_answer"] == info["answer_without_yes"] == 1
    assert info["_entry"]["haskell"] == 1


def test_training_only_uses_earlier_waves_and_holds_cohort_fixed(monkeypatch) -> None:
    waves = {2024: platform(["Pip", "Gradle", "A", "B"]), 2025: platform(["pip", "Gradle", "A", "B"])}
    waves[2025]["Platforms", "A"].update(adoption=.1)
    waves[2025]["Platforms", "B"].update(adoption=.3)
    calls = []

    def spy(past: dict, target: int) -> pd.DataFrame:
        assert set(past) == {2024} and target == 2025
        names = [name for _, name in past[2024]]
        calls.append(names)
        return pd.DataFrame(dict(category="Platforms", skill=names, adoption=.2, blend="STABLE"))

    monkeypatch.setattr(shift, "predict_year", spy)
    result = shift.compare(waves, 2025)
    assert calls[0][0] == "Pip" and calls[1][0] == "pip"
    assert result["matched"] == 3
    assert result["changed"] == 0
    assert result["methods"]["alias_blend"] == result["methods"]["blend"]


def test_fixed_rows_restore_order_without_admitting_extra_training_labels() -> None:
    original = pd.DataFrame(dict(category="Platforms", skill=["Pip", "A"], source_year=2025,
                                 actual_status=["STABLE", "RISING"], previous_log_growth=[.0, .1]))
    normalized = pd.DataFrame(dict(category="Platforms", skill=["A", "B", "pip"], source_year=2025,
                                   actual_status=["RISING", "STABLE", "STABLE"],
                                   previous_log_growth=[.1, .2, .4]))
    restored = shift.fixed_rows(original, normalized)
    expected = original.assign(previous_log_growth=[.4, .1])
    pd.testing.assert_frame_equal(restored, expected)
    with pytest.raises(ValueError, match="Unexpected change"):
        shift.fixed_rows(original, normalized.assign(actual_status="STABLE"))
    with pytest.raises(ValueError, match="dropped"):
        shift.fixed_rows(original, normalized.iloc[:2])
