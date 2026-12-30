"""Compare short-horizon demand models; choose policy only on development months."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import numpy as np,pandas as pd
from sklearn.ensemble import RandomForestClassifier,ExtraTreesClassifier,HistGradientBoostingClassifier,RandomForestRegressor,ExtraTreesRegressor
from sklearn.linear_model import LogisticRegression,Ridge,HuberRegressor
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from catboost import CatBoostClassifier
from threadpoolctl import threadpool_limits
from ML.monthly_demand import *
MODELS=["lr0.1n","lr0.1b","lr1n","lr1b","rf5n","rf5b","rf12n","rf12b","et5n","et5b","et12n","et12b","hgbn","hgbb","cbn","cbb","ridge5","ridge20","rfreg","etreg"]

def estimator(name):
    imp=SimpleImputer(strategy="median",add_indicator=True,keep_empty_features=True)
    balance="balanced" if name.endswith("b") else None
    if name.startswith("lr"):
        return make_pipeline(imp,StandardScaler(),LogisticRegression(C=float(name[2:-1]),class_weight=balance,max_iter=500)),False
    if name=="rfreg":
        return make_pipeline(imp,RandomForestRegressor(n_estimators=160,min_samples_leaf=6,random_state=42,n_jobs=2)),True
    if name=="etreg":
        return make_pipeline(imp,ExtraTreesRegressor(n_estimators=160,min_samples_leaf=6,random_state=42,n_jobs=2)),True
    if name.startswith("rf"):
        return make_pipeline(imp,RandomForestClassifier(n_estimators=160,min_samples_leaf=int(name[2:-1]),class_weight=balance,random_state=42,n_jobs=2)),False
    if name.startswith("et"):
        return make_pipeline(imp,ExtraTreesClassifier(n_estimators=160,min_samples_leaf=int(name[2:-1]),class_weight=balance,random_state=42,n_jobs=2)),False
    if name.startswith("hgb"):
        return HistGradientBoostingClassifier(max_depth=3,min_samples_leaf=8,learning_rate=.05,max_iter=100,class_weight=balance,random_state=42),False
    if name.startswith("cb"):
        return CatBoostClassifier(iterations=150,depth=3,learning_rate=.05,auto_class_weights="Balanced" if balance else None,verbose=False,thread_count=2,random_seed=42,allow_writing_files=False),False
    return make_pipeline(imp,StandardScaler(),Ridge(alpha=float(name[5:]))),True

def objective(m):
    q=m["DECLINING"];p,r=q["precision"],q["recall"]
    return .5*m["macro_f1"]+.25*min(p,r)+.25*2*p*r/max(1e-12,p+r)

def run(data, truth_col, growth_col):
    rows=[]
    for month in DEV+TEST:
        train,test=train_window(data,month,truth_col)
        if train.empty or test.empty:raise ValueError(f"Insufficient comparable data {month}")
        if len(set(train[truth_col]))!=3:raise ValueError("Training period lacks classes")
        core=test[["next_month","skill",truth_col]].rename(columns={truth_col:"truth"}).copy()
        # Persistence, trend persistence and mean-reversion are non-learning baselines.
        for name,val in [("all_stable",np.zeros(len(test))),
                         ("last_trend",np.expm1(test.growth1.fillna(0))),
                         ("trend3",np.expm1(test.growth3.fillna(0)/3)),
                         ("revert3",np.expm1(-test.reversion.fillna(0)))]:
            rows.append(core.assign(candidate=name,pred=as_class(np.asarray(val))))
        for group,features in {"demand":DEMAND_ONLY,"all":FEATURES}.items():
            f=[c for c in features if train[c].notna().any()]
            for name in MODELS:
                model,reg=estimator(name)
                with threadpool_limits(limits=2):
                    if reg:
                        model.fit(train[f],train[growth_col].clip(-.9,1.5))
                        pred=as_class(model.predict(test[f]))
                    else:
                        model.fit(train[f],train[truth_col]);pred=np.asarray(model.predict(test[f])).reshape(-1)
                rows.append(core.assign(candidate=group+"_"+name,pred=pred))
    rows=pd.concat(rows,ignore_index=True)
    totals=[]
    for name,p in rows.groupby("candidate"):
        dev=p[p.next_month.isin(DEV)];test=p[p.next_month.isin(TEST)]
        d=scores(dev.truth,dev.pred);t=scores(test.truth,test.pred)
        totals.append((objective(d),name,d,t))
    # No test-period metric in the selection key.
    selected=max(totals,key=lambda x:(x[0],x[1]))
    report={"selected":selected[1],"development":selected[2],"holdout":selected[3],
            "all_candidates":[{"candidate":name,"dev_score":val,"development":d,"holdout":t}
                              for val,name,d,t in sorted(totals,reverse=True)]}
    return report,rows

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("panel",type=Path);p.add_argument("--output-dir",type=Path,required=True)
    a=p.parse_args();a.output_dir.mkdir(parents=True,exist_ok=True)
    raw=pd.read_csv(a.panel);data=pooled_features(raw)
    # These are distinct targets; do not combine or compare them with annual SO decline.
    for name,truth,growth in [("pooled","observed","growth"),("standardized","observed_adjusted","adjusted_growth")]:
        print("starting",name,flush=True)
        report,rows=run(data,truth,growth)
        print(name,report["selected"],"DEV",report["development"],"TEST",report["holdout"],flush=True)
        (a.output_dir/(name+"_report.json")).write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
        rows.to_csv(a.output_dir/(name+"_predictions.csv"),index=False)
    # Export only 303 x 12 pooled/standardized aggregate records (no raw vacancy).
    cols=["month","skill","vacancies","descriptions","skill_mentions","salary_mentions","median_salary","share","adjusted_share"]
    data[cols].to_csv(a.output_dir/"monthly_pooled.csv",index=False,float_format="%.8g")
