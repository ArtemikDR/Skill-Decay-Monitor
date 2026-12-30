"""Separate, explicitly different task: next-year npm registry download share."""
from pathlib import Path
import json
import numpy as np,pandas as pd
from sklearn.linear_model import Ridge,LogisticRegression
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.metrics import f1_score,accuracy_score
from threadpoolctl import threadpool_limits
HERE=Path(__file__).resolve().parent
F=['npm_rel','npm_rel_6','npm_rel_3','npm_abs','npm_abs_3','npm_accel','npm_prior','npm_log_share','npm_dispersion']
L=np.array(['DECLINING','STABLE','RISING'])
def cls(v):return np.where(v<np.log(.9),L[0],np.where(v>np.log(1.1),L[2],L[1]))
def metric(x,p):
    y=x.observed.to_numpy();t=int(((y==L[0])&(p==L[0])).sum());fp=int(((y!=L[0])&(p==L[0])).sum());fn=int(((y==L[0])&(p!=L[0])).sum())
    return dict(n=len(x),found=t,false=fp,missed=fn,precision=t/max(1,t+fp),recall=t/max(1,t+fn),
                macro_f1=f1_score(y,p,labels=L,average='macro',zero_division=0),accuracy=accuracy_score(y,p))
def run():
    d=pd.read_csv(HERE/'npm_features.csv')
    k=['source_year','category','skill']
    nextw=d[k+['npm_log_share']].copy();nextw.source_year-=1
    d=d.merge(nextw,on=k,how='left',suffixes=('','_next'),validate='1:1')
    d['growth']=d.npm_log_share_next-d.npm_log_share
    d['observed']=cls(d.growth)
    out=[]
    for year in (2024,2025,2026):
        train=d[(d.source_year+1<year)&d.growth.notna()]
        cur=d[(d.source_year+1==year)&d.growth.notna()]
        # Coverage conditioned on source and next-year volume validity, explicitly reported.
        assert len(cur)>0 and train.source_year.max()<year-1
        scores={'persistence':cls(cur.npm_rel),'stable':np.full(len(cur),'STABLE')}
        for alpha in (3,20,100):
            model=make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler(),Ridge(alpha=alpha)).fit(train[F],train.growth.clip(-1,1))
            scores['ridge_'+str(alpha)]=cls(model.predict(cur[F]))
        for c in (.03,.3,3):
            model=make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler(),LogisticRegression(C=c,class_weight='balanced',max_iter=1000)).fit(train[F],train.observed)
            scores['lr_'+str(c)]=model.predict(cur[F])
        model=make_pipeline(SimpleImputer(strategy='median',add_indicator=True),ExtraTreesClassifier(n_estimators=200,min_samples_leaf=5,class_weight='balanced',random_state=42,n_jobs=2)).fit(train[F],train.observed)
        scores['forest']=model.predict(cur[F])
        for name,p in scores.items():out.append(cur[k+['observed','growth']].assign(target_year=year,prediction=p,model=name))
    a=pd.concat(out,ignore_index=True)
    def selection(x):
        s=metric(x,x.prediction);return .5*s['macro_f1']+.5*min(s['precision'],s['recall'])
    selected=max((selection(g[g.target_year<2026]),n) for n,g in a.groupby('model') if n not in ('stable','persistence'))[1]
    res={'selected':selected,'candidates':9,'results':{}}
    for n in (selected,'persistence','stable'):
        g=a[a.model==n]
        res['results'][n]={key:metric(q,q.prediction) for key,q in [('development',g[g.target_year<2026]),('test_2026',g[g.target_year==2026]),('all',g)]}
    (HERE/'npm_target_metrics.json').write_text(json.dumps(res,indent=2))
    a[a.model.isin([selected,'persistence','stable'])].to_csv(HERE/'npm_target_predictions.csv',index=False)
    print(json.dumps(res,indent=2))
if __name__=='__main__':
    with threadpool_limits(limits=2):run()
