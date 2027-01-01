import pandas as pd
import pytest


def test_catalog_marks_missing_questions_without_creating_observations():
    from scripts.validation_future import evaluate_catalog
    frame = pd.DataFrame(dict(category=["Languages"]*3+["IDE"]*3, skill=list("ABCDEF"), adoption=[.4]*6,
                              status=["STABLE","RISING","DECLINING"]*2, stable=["STABLE"]*6,
                              growth=[0,.25,-.25]*2))
    truth = {("Languages",s): {"mentions":100,"adoption":a} for s,a in zip("ABC", [.4,.5,.3])}
    result = evaluate_catalog(frame, truth)
    assert result["combined"]["matched"] == 3
    assert result["extra"]["matched"] == 0 and "mae_pp" not in result["extra"]
    truth.update({("IDE",s): {"mentions":70,"adoption":a} for s,a in zip("DEF", [.4,.5,.3])})
    updated = evaluate_catalog(frame, truth)
    assert updated["combined"]["matched"] == 6 and updated["extra"]["mae_pp"] == pytest.approx(0)
