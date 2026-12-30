"""Protect the experimental risk layer from changing the released v32 model."""
import pandas as pd

from ML.decline_risk_v33 import combine, metrics, known_rows


def test_outcomes_not_available_for_prediction_year():
    frame = known_rows(2024)
    current = frame.loc[frame.target_year.eq(2024)]
    assert len(current)
    assert current.growth.isna().all()
    assert frame.loc[frame.growth.notna(), "target_year"].max() == 2023
    assert frame.source_year.max() == 2023


def test_risk_tiers_do_not_overwrite_released_class_or_warning():
    original = pd.DataFrame({
        "target_year": [2027]*4, "category": ["IDE"]*4,
        "skill": ["A","B","C","D"],
        "status": ["DECLINING","STABLE","RISING","STABLE"],
        "decline_alert": [1,0,0,0],
    })
    scores = pd.DataFrame({
        "target_year": [2027]*3,"category": ["IDE"]*3,
        "skill": ["A","B","C"],"monitor_score": [0,.5,.1],
        "screen_score": [0,.1,.8], "stress_score": [.3,.2,.2],"all_catch_score":[.2,.2,.2],
    })
    d=combine(scores,original)
    assert d.status.tolist() == original.status.tolist()
    assert d.decline_alert.tolist() == original.decline_alert.tolist()
    assert d.monitor.tolist() == [True,True,False,False]
    assert d.screen.tolist() == [True,True,True,False]
    assert d.score_available.tolist() == [True,True,True,False]
    assert metrics([1,1,0,0],d.screen) == {
        "found":2,"false":1,"missed":0,"recall":1.0,"precision":2/3}
