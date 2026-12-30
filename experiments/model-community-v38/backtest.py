"""New tag-count features with time-local predictors and historical test splits."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import numpy as np,pandas as pd
from sklearn.ensemble import ExtraTreesClassifier,HistGradientBoostingClassifier,RandomForestClassifier
from sklearn.linear_model import LogisticRegression,Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.metrics import f1_score,accuracy_score
from catboost import CatBoostClassifier
from scipy.special import expit
from threadpoolctl import threadpool_limits
from ML import decline_risk_v33 as m
HERE=Path(__file__).resolve().parent
K=m.KEY;L=np.array(['DECLINING','STABLE','RISING'])
BASE=['gap','loyalty','balance','logshare','prev','long','delta','intentGrowth','new_interest','hist_plan_adjusted','hist_decline','hist_growth','geo_weighted','retain_rate','annual','half','quarter','recent','log_answered','se','log_mentions']
def metric(g,p):
    y=g.observed
    return dict(n=len(g),macro_f1=f1_score(y,p,labels=L,average='macro',zero_division=0),accuracy=accuracy_score(y,p),
                **{l.lower():m.metrics(y.eq(l),np.asarray(p)==l) for l in L})
def fit(train,cur,cols,name):
    f=[c for c in cols if train[c].notna().any()]
    im=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True)
    if name.startswith('lr'):
        e=make_pipeline(im,StandardScaler(),LogisticRegression(C=float(name[2:]),class_weight='balanced',max_iter=1000))
    elif name.startswith('ridge'):
        e=make_pipeline(im,StandardScaler(),Ridge(alpha=float(name[5:])))
        e.fit(train[f],np.log1p(train.growth).clip(-1,1))
        v=e.predict(cur[f]);lo=expit((np.log(.9)-v)/.1);hi=expit((v-np.log(1.1))/.1)
        return np.c_[lo,1-lo-hi,hi]
    elif name=='forest':e=make_pipeline(im,ExtraTreesClassifier(n_estimators=250,min_samples_leaf=8,class_weight='balanced',random_state=42,n_jobs=2))
    elif name=='rf':e=make_pipeline(im,RandomForestClassifier(n_estimators=250,min_samples_leaf=10,class_weight='balanced',random_state=42,n_jobs=2))
    elif name=='hgb':e=HistGradientBoostingClassifier(max_depth=3,min_samples_leaf=12,max_iter=120,learning_rate=.05,class_weight='balanced',random_state=42)
    elif name.startswith('cb'):e=CatBoostClassifier(iterations=200,depth=int(name[2:]),learning_rate=.05,auto_class_weights='Balanced',thread_count=2,random_seed=42,verbose=False,allow_writing_files=False)
    else:raise ValueError(name)
    e.fit(train[f],train.label)
    a=e.predict_proba(cur[f])
    return a[:,[list(e.classes_).index(x) for x in L]]
def run():
    d=m.known_rows(2027)
    ex=pd.read_csv(HERE/'tag_features.csv').drop(columns='tag')
    so=[c for c in ex if c.startswith('so_')]
    npm=pd.read_csv(HERE.parent/'model-ecosystem-v37/npm_features.csv')
    nc=[c for c in npm if c.startswith('npm_')]
    gh=pd.read_csv(HERE.parent/'model-quality-v34/github_features_selected.csv')
    gc=[c for c in gh if c.startswith('gh_')]
    d=d.merge(ex,on=m.b.KEYS,how='left',validate='1:1').merge(npm,on=m.b.KEYS,how='left',validate='1:1').merge(gh,on=m.b.KEYS,how='left',validate='1:1')
    d['label']=np.where(d.growth<-.1,L[0],np.where(d.growth>.1,L[2],L[1]))
    for c in so+nc+gc: d[c+'_rank']=d.groupby(['source_year','category'])[c].rank(pct=True)
    truth=pd.read_csv(HERE.parent/'decline-v33/historical_evaluation.csv')[K+['status','observed']]
    sets={'base':BASE,'tag':BASE+so,'tag_rank':BASE+so+[c+'_rank' for c in so],
          'external_control':BASE+nc+gc,'all_sources':BASE+so+nc+gc,
          'all_rank':BASE+so+nc+gc+[c+'_rank' for c in so+nc+gc]}
    models=['lr0.03','lr0.3','ridge10','ridge50','forest','rf','hgb','cb3','cb5']
    raw=[];coverage=[]
    for year in (2024,2025,2026):
        train=d[d.target_year.lt(year)&d.target_year.ge(2019)&d.growth.notna()]
        cur=d[d.target_year.eq(year)].copy()
        cr=cur[K+['so_q_rel','npm_rel','gh_latest_weighted']].merge(truth,on=K,validate='1:1')
        coverage.append(dict(year=year,n=len(cr),tag=int(cr.so_q_rel.notna().sum()),tag_declines=int((cr.so_q_rel.notna()&cr.observed.eq(L[0])).sum()),any_source=int(cr[['so_q_rel','npm_rel','gh_latest_weighted']].notna().any(axis=1).sum())))
        for key,f in sets.items():
            for model in models:
                p=fit(train,cur,f,model)
                g=cur[K].assign(p0=p[:,0],p1=p[:,1],p2=p[:,2]).merge(truth,on=K,validate='1:1').assign(candidate=key+'__'+model)
                raw.append(g)
            print(year,key,flush=True)
    raw=pd.concat(raw,ignore_index=True)
    runs=[]
    # Blending released status with new probability, and class prior offset, fixed menu.
    for name,g in raw.groupby('candidate'):
        probs=g[['p0','p1','p2']].to_numpy()
        baseline=np.eye(3)[pd.Categorical(g.status,categories=L).codes]
        for blend in (0,.25,.5):
            mat=(1-blend)*probs+blend*baseline
            for factor in (.8,1,1.25,1.5):
                mat2=mat.copy();mat2[:,0]*=factor
                runs.append(g[K+['status','observed']].assign(prediction=L[mat2.argmax(axis=1)],candidate=f'{name}__b{blend}__d{factor}'))
    out=pd.concat(runs,ignore_index=True)
    assert out.groupby('candidate').size().eq(437).all()
    results=[];selection=[]
    for name,g in out.groupby('candidate'):
        dv=metric(g[g.target_year<2026],g.loc[g.target_year<2026,'prediction'])
        te=metric(g[g.target_year==2026],g.loc[g.target_year==2026,'prediction'])
        v=dv['declining'];score=.5*dv['macro_f1']+.5*min(v['precision'],v['recall'])
        selection.append((score,name))
        for split,s in [('development',dv),('test_2026',te)]:
            results.append(dict(candidate=name,split=split,macro_f1=s['macro_f1'],accuracy=s['accuracy'],**s['declining']))
    best=max(selection)[1]
    selected={}
    for family in sets:
        selected[family]=max((score,name) for score,name in selection if name.startswith(family+'__'))[1]
    selected['overall']=best
    metrics={}
    for family,name in selected.items():
        g=out[out.candidate==name]
        metrics[family]={'candidate':name}
        for key,q in [('development',g[g.target_year<2026]),('test_2026',g[g.target_year==2026]),('all',g)]:
            metrics[family][key]={'forecast':metric(q,q.prediction),'v32':metric(q,q.status)}
    pd.DataFrame(results).to_csv(HERE/'candidate_comparison.csv',index=False)
    out[out.candidate.isin(selected.values())].to_csv(HERE/'selected_predictions.csv',index=False)
    (HERE/'metrics.json').write_text(json.dumps({'coverage':coverage,'base_models':len(sets)*len(models),'rules':len(selection),'selected':selected,'metrics':metrics},indent=2))
    print(json.dumps({'coverage':coverage,'selected':selected,'metrics':metrics},indent=2),flush=True)
if __name__=='__main__':
    with threadpool_limits(limits=2):run()
