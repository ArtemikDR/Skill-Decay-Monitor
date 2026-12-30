from ML.quality_gate import Evaluation, assess

BASE = Evaluation(24,14,14,.6706)

def test_historical_claim_does_not_pass_independent_gate():
    accepted,reasons=assess(Evaluation(35,3,3,.85),BASE,independent_holdout=False)
    assert not accepted
    assert "Нет нового независимого контрольного периода" in reasons

def test_high_recall_with_false_alarms_does_not_pass():
    assert not assess(Evaluation(38,100,0,.70),BASE,independent_holdout=True)[0]

def test_precise_but_missing_spads_does_not_pass():
    assert not assess(Evaluation(9,0,29,.80),BASE,independent_holdout=True)[0]

def test_release_requires_all_conditions_in_comparable_sample():
    assert assess(Evaluation(34,4,4,.78),BASE,independent_holdout=True)[0]
    assert not assess(Evaluation(34,4,4,.60),BASE,independent_holdout=True)[0]
    assert not assess(Evaluation(34,4,1,.78),BASE,independent_holdout=True)[0]
