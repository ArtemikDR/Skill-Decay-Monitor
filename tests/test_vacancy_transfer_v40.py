"""Research panel checks: future outcomes cannot change past feature vectors."""
import importlib.util
from pathlib import Path
import pandas as pd
import numpy as np
import pytest
spec=importlib.util.spec_from_file_location('v40_external',Path(__file__).resolve().parents[1]/'experiments/model-vacancy-v40/backtest.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def sample():
    return pd.DataFrame([dict(month=str(month),category='Languages',skill='Test',vacancies=1000,mentions=50) for month in pd.period_range('2020-01','2021-12',freq='M')])

def test_future_quarter_changes_label_only():
    a=sample();b=a.copy();b.loc[b.month.str.startswith(('2021-10','2021-11','2021-12')),'mentions']=5
    old=m.panel_features(a);new=m.panel_features(b)
    x=old[old.target.eq(pd.Period('2021Q4'))].iloc[0];y=new[new.target.eq(pd.Period('2021Q4'))].iloc[0]
    np.testing.assert_allclose(x[m.COLS].astype(float),y[m.COLS].astype(float),equal_nan=True)
    assert x.observed=='STABLE' and y.observed=='DECLINING'

def test_incomplete_interior_month_rejected():
    with pytest.raises(AssertionError):m.panel_features(sample().query("month != '2020-05'"))
