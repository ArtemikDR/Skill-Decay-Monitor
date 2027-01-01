"""Independent vacancy-demand benchmark: no production changes and no SO label mixing."""
from pathlib import Path
import json
import pandas as pd,numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import f1_score,accuracy_score
from threadpoolctl import threadpool_limits
HERE=Path(__file__).resolve().parent
L=['DECLINING','STABLE','RISING']
COLS=['logshare','logcount','q_change','q_change2','accel','last_month_change','month_vol','seasonal','q_prevyear','logden_change','quarter_sin','quarter_cos']

def label(r):return np.where(r<-.1,L[0],np.where(r>.1,L[2],L[1]))
def metric(g,p):
    y=np.asarray(g.observed);p=np.asarray(p);d={'n':len(y),'macro_f1':f1_score(y,p,labels=L,average='macro',zero_division=0),'accuracy':accuracy_score(y,p)}
    for k in L:
        tp=int(((y==k)&(p==k)).sum());fp=int(((y!=k)&(p==k)).sum());fn=int(((y==k)&(p!=k)).sum());d[k.lower()]=dict(tp=tp,fp=fp,fn=fn,precision=tp/(tp+fp) if tp+fp else 0.,recall=tp/(tp+fn) if tp+fn else 0.)
    return d

def panel_features(a):
    a=a.sort_values(['category','skill','month']).copy()
    assert not a.duplicated(['category','skill','month']).any()
    assert a.groupby(['category','skill']).month.nunique().eq(a.month.nunique()).all()
    assert set(a.month)==set(pd.period_range(a.month.min(),a.month.max(),freq='M').astype(str))
    a['quarter']=pd.PeriodIndex(a.month,freq='M').asfreq('Q');a['share']=(a.mentions+.5)/(a.vacancies+1)
    q=a.groupby(['category','skill','quarter'],observed=True).agg(n=('month','size'),mentions=('mentions','sum'),vacancies=('vacancies','sum'),month_vol=('share','std'),first=('share','first'),last=('share','last')).reset_index()
    q=q[q.n.eq(3)].sort_values(['category','skill','quarter']);q['share']=(q.mentions+.5)/(q.vacancies+1)
    q['raw_share']=q.mentions/q.vacancies;q['logshare']=np.log(q.share);q['logcount']=np.log1p(q.mentions)
    gb=q.groupby(['category','skill'],observed=True)
    q['q_change']=q.logshare-gb.logshare.shift(1);q['q_change2']=gb.logshare.shift(1)-gb.logshare.shift(2);q['accel']=q.q_change-q.q_change2
    q['last_month_change']=np.log(q['last']/q['first']);q['month_vol']=q.month_vol/q.share
    # Historical same-season next-quarter change available one year earlier.
    q['seasonal']=gb.logshare.shift(3)-gb.logshare.shift(4);q['q_prevyear']=q.logshare-gb.logshare.shift(4)
    q['logden_change']=np.log(q.vacancies/gb.vacancies.shift(1));q['quarter_sin']=np.sin(2*np.pi*q.quarter.dt.quarter/4);q['quarter_cos']=np.cos(2*np.pi*q.quarter.dt.quarter/4)
    q['target']=q.quarter+1;q['future_share']=gb.raw_share.shift(-1);q['observed']=label(q.future_share/q.raw_share-1)
    # Eligibility depends only on source window, not next-quarter mention count.
    return q[q.mentions.ge(30)&q.vacancies.ge(500)&q.q_change.notna()&q.future_share.notna()].copy()

def fit(name,t,v):
    im=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True)
    if name=='logistic':est=make_pipeline(im,StandardScaler(),LogisticRegression(C=.3,class_weight='balanced',max_iter=1000))
    elif name=='hgb':est=HistGradientBoostingClassifier(max_depth=3,min_samples_leaf=15,max_iter=120,learning_rate=.05,class_weight='balanced',random_state=42)
    else:raise ValueError(name)
    est.fit(t[COLS],t.observed);return est.predict(v[COLS])

def walk(d):
    rows=[]
    for target in sorted(d.target.unique()):
        if target.year<2022:continue
        t=d[d.target<target];v=d[d.target.eq(target)]
        assert t.target.max()<=target-1
        for name in ['logistic','hgb']:
            p=fit(name,t,v);rows.append(v[['target','category','skill','observed']].assign(prediction=p,model=name,split='time'))
        for name,p in [('persistence',label(np.expm1(v.q_change))),('stable',np.repeat(L[1],len(v)))]:
            rows.append(v[['target','category','skill','observed']].assign(prediction=p,model=name,split='time'))
        # Fixed model, no model selection across seen categories. At all training times exclude held-out category.
        for cat,g in v.groupby('category'):
            train=t[t.category.ne(cat)];p=fit('logistic',train,g)
            rows.append(g[['target','category','skill','observed']].assign(prediction=p,model='logistic',split='time_and_category'))
    out=pd.concat(rows,ignore_index=True);out['year']=out.target.dt.year
    dv=out[out.year.eq(2022)&out.split.eq('time')&out.model.isin(['logistic','hgb'])]
    vals={k:metric(g,g.prediction) for k,g in dv.groupby("model")}
    selected=max(vals,key=lambda k: .5*vals[k]['macro_f1']+.5*min(vals[k]['declining']['precision'],vals[k]['declining']['recall']))
    result={'selected_on_2022':selected,'eligible_rows':{str(k):int(v) for k,v in d.groupby('target').size().items()},'metrics':{}}
    for (split,model,year),g in out.groupby(['split','model','year']):
        result['metrics'][f'{split}_{model}_{year}']=metric(g,g.prediction)
    for (split,model),g in out[out.year.eq(2023)].groupby(['split','model']):
        assert len(g)==len(d[d.target.dt.year.eq(2023)])
        assert not g.duplicated(['target','category','skill']).any()
    out.to_csv(HERE/'predictions.csv',index=False)
    return result
if __name__=='__main__':
    a=pd.read_csv(HERE/'monthly_panel.csv');d=panel_features(a)
    with threadpool_limits(limits=2):r=walk(d)
    (HERE/'metrics.json').write_text(json.dumps(r,indent=2));print(json.dumps(r,indent=2))
