"""Fixed year-forward and whole-category-held-out transfer audit on original survey population.
This is a diagnostic on already viewed 2024-26 outcomes, not an independent release trial.
"""
from pathlib import Path
import sys,json
import pandas as pd,numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parents[1]))
from ML import decline_risk_v33 as m
from backtest import metric,label,L
KEY=m.KEY
# Source-year observations only; avoid category-specific fitted residual or label rate.
FEATURES=['gap','loyalty','balance','logshare','prev','long','delta','intentGrowth','new_interest','annual','half','quarter','recent','log_answered','se','log_mentions','retain_rate']

def fit(t,v):
    cols=[c for c in FEATURES if t[c].notna().any()]
    clf=make_pipeline(SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True),StandardScaler(),LogisticRegression(C=.3,class_weight='balanced',max_iter=1000))
    clf.fit(t[cols],t.observed);return clf.predict(v[cols])

def run():
    truth=pd.read_csv(HERE.parent/'decline-v33/historical_evaluation.csv')[KEY+['status','observed']]
    rows=[]
    for year in (2024,2025,2026):
        d=m.known_rows(year);train=d[d.growth.notna()&d.target_year.lt(year)&d.target_year.ge(2019)].copy();train['observed']=label(train.growth)
        q=d[d.target_year.eq(year)].merge(truth,on=KEY,validate='1:1');q['time']=fit(train,q)
        q['time_and_category']='';q['persistence']=label(np.expm1(q.prev.fillna(0)))
        for cat,g in q.groupby('category'):
            t=train[train.category.ne(cat)];assert not t.category.eq(cat).any() and t.target_year.max()<year
            q.loc[g.index,'time_and_category']=fit(t,g)
        rows.append(q[KEY+['observed','status','time','time_and_category','persistence']])
    a=pd.concat(rows,ignore_index=True);assert len(a)==437 and a.observed.eq(L[0]).sum()==79
    metrics={}
    for name in ['status','time','time_and_category','persistence']:
        metrics[name]={'all':metric(a,a[name]),'2026':metric(a[a.target_year.eq(2026)],a.loc[a.target_year.eq(2026),name]),'by_category':{k:metric(g,g[name]) for k,g in a.groupby('category')}}
    a.to_csv(HERE/'survey_transfer_predictions.csv',index=False);(HERE/'survey_transfer_metrics.json').write_text(json.dumps(metrics,indent=2));print(json.dumps(metrics,indent=2))
if __name__=='__main__':
    with threadpool_limits(limits=2):run()
