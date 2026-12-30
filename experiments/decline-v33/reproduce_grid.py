"""Recompute exploratory 49-config design. Run from repository root.

This script deliberately reports the 2026 holdout separately. Never choose a
deployment policy by maximizing its score on the holdout.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd()))

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from ML.decline_risk_v33 import BASIC,HIST,KEY,known_rows,audit_baseline,metrics
from ML import forecast_v25 as b

MODELS=("lr0.01","lr0.1","lr1","et8","et20","rf8","rf20","hgb12","hgb30","cb3","cb5")
HIST_MODELS=("lr0.01","lr0.1","et8","et20","rf8","rf20","hgb12","cb3")

def estimator(name):
    imp=SimpleImputer(strategy="median",add_indicator=True,keep_empty_features=True)
    if name.startswith("lr"):
        return make_pipeline(imp,StandardScaler(),
            LogisticRegression(C=float(name[2:]),class_weight="balanced",max_iter=1000,random_state=42))
    if name.startswith("et"):
        return make_pipeline(imp,ExtraTreesClassifier(n_estimators=250,min_samples_leaf=int(name[2:]),
            class_weight="balanced",random_state=42,n_jobs=2))
    if name.startswith("rf"):
        return make_pipeline(imp,RandomForestClassifier(n_estimators=250,min_samples_leaf=int(name[2:]),
            class_weight="balanced_subsample",random_state=42,n_jobs=2))
    if name.startswith("hgb"):
        return HistGradientBoostingClassifier(max_depth=3,min_samples_leaf=int(name[3:]),
            learning_rate=.06,max_iter=100,class_weight="balanced",random_state=42)
    return CatBoostClassifier(iterations=250,depth=int(name[2:]),learning_rate=.05,
        auto_class_weights="Balanced",verbose=False,thread_count=2,random_seed=42,allow_writing_files=False)

def predictions():
    out=[]
    for year in (2024,2025,2026):
        d=known_rows(year)
        train=d.loc[d.target_year.ge(2019)&d.target_year.lt(year)&d.growth.notna()]
        current=d.loc[d.target_year.eq(year)]
        rel=[c for c in d if c.endswith("_rel")]+["category"+c for c in b.ALL]+["devcategory"+c for c in b.ALL]
        sets={"basic":BASIC,"relative":BASIC+rel,"rank":BASIC+rel+[c for c in d if c.startswith("is_")],
              "hist":BASIC+HIST,"hist-relative":BASIC+rel+HIST}
        # Fit using only historical labels, then attach v32 observed truth.
        baseline=audit_baseline(year)[KEY+["status","observed"]]
        for setname,fields in sets.items():
            fields=[f for f in fields if train[f].notna().any()]
            for name in HIST_MODELS if setname.startswith("hist") else MODELS:
                model=estimator(name)
                with threadpool_limits(limits=2):
                    model.fit(train[fields],train.y)
                    scores=model.predict_proba(current[fields])[:,1]
                panel=current[KEY].assign(p=scores).merge(baseline,on=KEY,validate="1:1")
                out.append(panel.assign(features=setname,model=name))
    return pd.concat(out,ignore_index=True)

def choose(data, target):
    dev=data.loc[data.target_year.lt(2026)]
    test=data.loc[data.target_year.eq(2026)]
    def result(d,t):
        return metrics(d.observed.eq("DECLINING"), d.status.eq("DECLINING")|d.p.ge(t))
    options=[(result(dev,t),t) for t in np.unique(dev.p)]
    m,t=max((x for x in options if x[0]["recall"]>=target),
            key=lambda x:(x[0]["precision"],x[0]["recall"],x[1]))
    return t,m,result(test,t)

if __name__=="__main__":
    data=predictions()
    rows=[]
    for (features,model),d in data.groupby(["features","model"]):
        for target in (.8,.9,1.):
            t,dev,test=choose(d,target)
            rows.append({"features":features,"model":model,"development_recall_target":target,
                "threshold":t,**{"dev_"+k:v for k,v in dev.items()},**{"2026_"+k:v for k,v in test.items()}})
    pd.DataFrame(rows).to_csv("candidate_comparison_recomputed.csv",index=False)
