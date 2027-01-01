from dashboard.services.forecast import current
from ML.decay_score import WEIGHTS, score


def test_decay_weights():
    assert WEIGHTS == (1, 99, 0)
    for row in current():
        assert row['decay_index'] == score(row)
