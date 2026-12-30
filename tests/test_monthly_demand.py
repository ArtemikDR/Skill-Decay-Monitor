import pandas as pd
from pandas.testing import assert_frame_equal
from ML.monthly_demand import pooled_features,train_window,detect_observed_declines,FEATURES

def sample():
    rows=[]
    for i,month in enumerate(["2023-08","2023-09","2023-10","2023-11","2023-12","2024-01","2024-02"]):
        for skill in ["A","B"]:
            k=(150 if i<3 else 15) if skill=="A" else 60
            for region,role in [("moscow","systems"),("all_major","all_it")]:
                rows.append(dict(month=month,region=region,role=role,skill=skill,
                    vacancies=1000,descriptions=1000,skill_mentions=k,salary_mentions=min(k,20),
                    median_salary=100000 if k>=20 else None))
    return pd.DataFrame(rows)

def test_future_counts_do_not_change_source_features_or_eligibility():
    raw=sample();before=pooled_features(raw)
    changed=raw.copy(); changed.loc[(changed.month=="2024-02")&(changed.skill=="B"),"skill_mentions"]=200
    after=pooled_features(changed)
    cols=["month","skill","eligible"]+FEATURES
    assert_frame_equal(before.loc[before.month.lt("2024-02"),cols].reset_index(drop=True),
                       after.loc[after.month.lt("2024-02"),cols].reset_index(drop=True))

def test_training_window_excludes_test_label():
    d=pooled_features(sample())
    train,test=train_window(d,"2024-02")
    assert train.next_month.lt("2024-02").all()
    assert test.next_month.eq("2024-02").all()

def test_observed_detection_only_after_both_windows():
    d=detect_observed_declines(sample())
    assert d.detected_month.min()=="2024-01"
    january=d[d.detected_month.eq("2024-01")].set_index("skill")
    assert bool(january.loc["A","observed_decline_signal"])
    assert not bool(january.loc["B","observed_decline_signal"])
    assert january.loc["A","relative_change"]<-.8
