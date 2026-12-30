# =============================================================================
# Модуль: tests/test_salary_groups.py
# Назначение: Проверка сопоставимости зарплат в выдаче hh.ru и ответе сайта.
# Входные данные: Смоделированные вакансии с разными единицами оплаты.
# Выходные данные: Проверки статистики зарплат, подписей и независимости индексов.
# Зависимости: pytest, dashboard.app, src.analytics.hh_analyzer.
# Версия: 0.9
# =============================================================================

from typing import Any

import pytest

from dashboard.app import app, client
from src.analytics.hh_analyzer import HHAnalyzer


def pay(low: int | None, high: int | None, currency: str = 'RUR', gross: bool = True,
        mode: str = 'MONTH') -> dict[str, Any]:
    return {'salary_range': {'from': low, 'to': high, 'gross': gross, 'currency': currency,
                             'mode': {'id': mode}, 'frequency': {'id': 'MONTHLY'}}}


def analyse(*items: dict[str, Any]) -> dict[str, Any]:
    return HHAnalyzer().analyze_profession_with_verdict({'items': list(items)}, 'Python')


def test_mixed_groups_do_not_form_a_single_salary() -> None:
    result = analyse(pay(90_000, 110_000), pay(130_000, None, 'rub'),
                     pay(None, 80_000, gross=False), pay(1_200, None, 'USD'),
                     pay(600, 800, mode='HOUR'), pay(4_000, None, mode='SHIFT'))
    assert result['median_salary'] is None
    groups = result['salary_groups']
    assert groups[0] == dict(currency='RUR', gross=True, mode='MONTH', count=2,
                             median=115_000, one_sided_count=1)
    actual = {(g['currency'], g['gross'], g['mode']): g['median'] for g in groups}
    assert actual == {('RUR', True, 'MONTH'): 115_000, ('RUR', False, 'MONTH'): 80_000,
                      ('USD', True, 'MONTH'): 1_200, ('RUR', True, 'HOUR'): 700,
                      ('RUR', True, 'SHIFT'): 4_000}
    displays = [row['Зарплата'] for row in result['vacancies']]
    assert 'до вычета налогов' in displays[0]
    assert 'на руки' in displays[2]
    assert 'за час' in displays[4]
    assert 'за смену' in displays[5]


def test_monthly_rubles_include_open_bounds_but_not_missing_data() -> None:
    rows = [pay(70_000, None), pay(None, 80_000), pay(90_000, 110_000), {}]
    result = analyse(*rows)
    assert result['median_salary'] == 80_000
    assert result['salary_groups'][0]['one_sided_count'] == 2
    assert result['salary_missing_count'] == 1
    assert analyse(*reversed(rows))['salary_groups'] == result['salary_groups']


def test_legacy_amount_and_new_mode_are_combined_only_once() -> None:
    salary = {'from': 10_000, 'currency': 'RUR', 'gross': False}
    mode = {'mode': {'id': 'SERVICE'}}
    result = analyse({'salary': salary, 'salary_range': mode},
                     {'salary': salary, 'salary_range': {**salary, **mode}},
                     {'salary': salary, **pay(1000, 3000, 'USD', False, 'SERVICE')})
    assert result['median_salary'] is None
    assert [g['count'] for g in result['salary_groups']] == [2, 1]
    assert [g['median'] for g in result['salary_groups']] == [10_000, 2_000]


def test_missing_metadata_is_displayed_without_assumptions() -> None:
    result = analyse({'salary': {'from': 2000, 'gross': False, 'mode': 'MONTH'}},
                     {'salary': {'from': 2000, 'currency': 'USD', 'mode': 'MONTH'}},
                     {'salary': {'to': 3000, 'currency': 'RUR', 'gross': True,
                                 'frequency': {'id': 'MONTHLY'}}},
                     pay(1000, None, mode='UNKNOWN'))
    assert result['salary_groups'] == []
    assert result['salary_incomplete_count'] == 4
    assert result['median_salary'] is None
    displays = [row['Зарплата'] for row in result['vacancies']]
    assert 'валюта не указана' in displays[0] and 'RUR' not in displays[0]
    assert 'налоги не уточнены' in displays[1]
    assert 'период не указан' in displays[2]


@pytest.mark.parametrize('bad', [None, [], '1500', {'from': -1}, {'to': True},
                                 {'from': 100, 'to': 50}, {'from': float('nan')},
                                 {'from': 0}, {'from': float('inf')}, {'from': 10**400}])
def test_bad_salary_does_not_break_search(bad: Any) -> None:
    result = analyse({'salary': bad})
    assert result['vacancies'][0]['Зарплата'] == '—'
    assert result['salary_missing_count'] == 1
    assert result['salary_groups'] == []
    assert result['median_salary'] is None


def test_endpoint_preserves_salary_metadata_and_skill_indices(monkeypatch: pytest.MonkeyPatch) -> None:
    vacancies = [{'name': 'Python', **row} for row in
                 [pay(1500, 2500, 'USD'), pay(70_000, None), {'salary': {'from': 5000}}, {}]]
    monkeypatch.setattr(client, 'search_vacancies', lambda *_: {'items': vacancies, 'found': 4})
    reply = app.test_client().get('/api/vacancies?q=Python')
    assert reply.status_code == 200
    data = reply.get_json()
    assert data['median_salary'] is None
    assert sum(g['count'] for g in data['salary_groups']) == 2
    assert data['salary_missing_count'] == data['salary_incomplete_count'] == 1
    baseline = analyse(*[{'name': 'Python'} for _ in vacancies])
    for key in ('classification', 'avg_decay_index', 'top_skills'):
        assert data[key] == baseline[key]


def test_legacy_widget_is_never_given_foreign_or_non_monthly_amounts() -> None:
    assert analyse(pay(2500, None, 'USD'))['median_salary'] is None
    assert analyse(pay(500, 700, mode='HOUR'))['median_salary'] is None
    mixed = analyse(pay(80_000, None), {'salary': {'from': 600}})
    assert mixed['median_salary'] is None
    assert mixed['salary_groups'][0]['median'] == 80_000
    assert mixed['salary_incomplete_count'] == 1


def test_frequency_does_not_change_rate_period() -> None:
    row = pay(70_000, 90_000)
    row['salary_range']['frequency'] = {'id': 'TWICE_PER_MONTH'}
    result = analyse(row, pay(70_000, None))
    assert len(result['salary_groups']) == 1
    assert result['median_salary'] == 75_000
