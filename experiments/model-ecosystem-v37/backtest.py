"""Evaluate npm download history as a proxy, without modifying production."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression,Ridge
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.metrics import f1_score,accuracy_score
from threadpoolctl import threadpool_limits
from ML import decline_risk_v33 as m

HERE=Path(__file__).resolve().parent
K=m.KEY
L=np.array(['DECLINING','STABLE','RISING'])
BASE=['adoption','loyalty','gap','balance','logshare','prev','long','delta','intentGrowth','new_interest',
      'hist_plan_adjusted','hist_growth','hist_decline','annual','half','quarter','recent','log_mentions','se']
NPM=['npm_rel','npm_rel_6','npm_rel_3','npm_abs','npm_abs_3','npm_accel','npm_prior','npm_log_share','npm_dispersion']

def make_features():
    a=pd.read_csv(HERE/'npm_monthly.csv')
    mp=pd.read_csv(HERE/'packages.csv')
    a['source_year']=a.month.str[:4].astype(int)
    a['month_no']=a.month.str[-2:].astype(int)
    assert not a.duplicated(['package','month']).any()
    r=a[a.package=='__registry__'][['month','downloads']].rename(columns={'downloads':'all_downloads'})
    a=a[a.package!='__registry__'].merge(r,on='month',validate='m:1')
    # Annual matched January–November, historical count threshold prevents using pre-release zeros.
    a=a.merge(mp,on='package',validate='m:1')
    norm=a.assign(share=a.downloads/a.all_downloads)
    old=norm[['package','source_year','month_no','downloads','share']].copy()
    old.source_year+=1
    a=norm.merge(old,on=['package','source_year','month_no'],suffixes=('','_prior'),how='left',validate='1:1')
    rows=[]
    for (year,cat,skill),g in a.groupby(['source_year','category','skill']):
        g=g.sort_values('month_no')
        if len(g)!=11 or g.month_no.tolist()!=list(range(1,12)): continue
        if g.downloads.sum()<10000 or g.downloads_prior.sum()<10000 or (g.downloads<500).any() or (g.downloads_prior<500).any() or g.downloads_prior.isna().any():continue
        rel=np.log(g.share/g.share_prior).to_numpy()
        absolute=np.log(g.downloads/g.downloads_prior).to_numpy()
        rows.append(dict(source_year=year,category=cat,skill=skill,npm_rel=np.median(rel),
                          npm_rel_6=np.median(rel[-6:]),npm_rel_3=np.median(rel[-3:]),
                          npm_abs=np.median(absolute),npm_abs_3=np.median(absolute[-3:]),
                          npm_accel=np.median(rel[-3:])-np.median(rel[:8]),
                          npm_log_share=np.log(g.downloads.sum()/g.all_downloads.sum()),
                          npm_dispersion=np.std(rel)))
    f=pd.DataFrame(rows);prior=f[['source_year','category','skill','npm_rel']].rename(columns={'npm_rel':'npm_prior'});prior.source_year+=1
    f=f.merge(prior,on=['source_year','category','skill'],how='left',validate='1:1')
    f.to_csv(HERE/'npm_features.csv',index=False)
    return f

def metric(g,p):
    y=g.observed
    return dict(n=len(g),macro_f1=f1_score(y,p,labels=L,average='macro',zero_division=0),
                accuracy=accuracy_score(y,p),**{l.lower():m.metrics(y.eq(l),np.asarray(p)==l) for l in L})

def fit_predict(train,current,cols,method):
    cols=[c for c in cols if train[c].notna().any()]
    imputer=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True)
    if method.startswith('lr'):
        model=make_pipeline(imputer,StandardScaler(),LogisticRegression(C=float(method[2:]),max_iter=1500,class_weight='balanced'))
    elif method.startswith('ridge'):
        model=make_pipeline(imputer,StandardScaler(),Ridge(alpha=float(method[5:])))
        model.fit(train[cols],np.log1p(train.growth).clip(-1,1))
        pred=model.predict(current[cols])
        return np.where(pred<np.log(.9),L[0],np.where(pred>np.log(1.1),L[2],L[1]))
    elif method=='forest':
        model=make_pipeline(imputer,ExtraTreesClassifier(n_estimators=250,min_samples_leaf=5,class_weight='balanced',random_state=42,n_jobs=2))
    elif method=='hgb':
        model=HistGradientBoostingClassifier(max_depth=3,min_samples_leaf=10,max_iter=100,learning_rate=.06,class_weight='balanced',random_state=42)
    else:raise ValueError(method)
    model.fit(train[cols],train.label)
    return model.predict(current[cols])

def run():
    npm=make_features()
    d=m.known_rows(2027).merge(npm,on=m.b.KEYS,how='left',validate='1:1')
    d['label']=np.where(d.growth<-.1,L[0],np.where(d.growth>.1,L[2],L[1]))
    truth=pd.read_csv(HERE.parent/'decline-v33/historical_evaluation.csv')[K+['status','observed']]
    outputs=[];coverage=[]
    for year in [2024,2025,2026]:
        train=d[d.target_year.lt(year)&d.growth.notna()&d.npm_rel.notna()].copy()
        cur=d[d.target_year.eq(year)&d.npm_rel.notna()].copy()
        check=cur[K].merge(truth,on=K,validate='1:1')
        coverage.append(dict(year=year,training=len(train),covered=len(check),declines=int(check.observed.eq(L[0]).sum()),unique_skills=int(cur.skill.nunique())))
        assert len(train)>40
        for kind,features in [('survey',BASE),('npm_only',NPM),('combined',BASE+NPM)]:
            for method in ['lr0.03','lr0.3','lr3','ridge5','ridge30','forest','hgb']:
                pred=fit_predict(train,cur,features,method)
                g=cur[K].assign(new_prediction=pred).merge(truth,on=K,validate='1:1')
                outputs.append(g.assign(candidate=kind+'_'+method))
        # Fixed relative-share heuristic (not equivalent to annual survey usage).
        for col in ['npm_rel','npm_rel_3','npm_abs']:
            p=np.where(cur[col]<np.log(.9),L[0],np.where(cur[col]>np.log(1.1),L[2],L[1]))
            outputs.append(cur[K].assign(new_prediction=p).merge(truth,on=K,validate='1:1').assign(candidate='rule_'+col))
        print('year',year,'covered',len(check),'train',len(train),flush=True)
    p=pd.concat(outputs,ignore_index=True)
    # Each candidate modifies only covered skills; others retain released prediction.
    full=[]
    for name,g in p.groupby('candidate'):
        q=truth.merge(g[K+['new_prediction']],on=K,how='left',validate='1:1')
        q['covered']=q.new_prediction.notna()
        q['prediction']=q.new_prediction.fillna(q.status)
        full.append(q.assign(candidate=name))
    full=pd.concat(full,ignore_index=True)
    assert full.groupby('candidate').size().eq(437).all()
    def score(g):
        q=metric(g,g.prediction);a=q['declining'];return .5*q['macro_f1']+.5*min(a['precision'],a['recall'])
    # Select source-only control and combined model on the same previous periods.
    selected={}
    for family in ['survey','npm_only','combined','rule']:
        candidates=[(score(g[g.target_year<2026]),name) for name,g in full.groupby('candidate') if name.startswith(family+'_')]
        selected[family]=max(candidates)[1]
    # Include unmodified v32 as benchmark, always score all original observations.
    summary={}
    for family,name in selected.items():
        g=full[full.candidate==name].copy()
        summary[family]={'candidate':name,'periods':{}}
        for split,q in [('development',g[g.target_year<2026]),('test_2026',g[g.target_year==2026]),('all',g)]:
            c=q[q.covered]
            summary[family]['periods'][split]={'all':metric(q,q.prediction),'covered':metric(c,c.prediction),'v32_covered':metric(c,c.status),'v32_all':metric(q,q.status)}
    comparison=[]
    for name,g in full.groupby('candidate'):
        for split,q in [('development',g[g.target_year<2026]),('test_2026',g[g.target_year==2026])]:
            z=metric(q,q.prediction);comparison.append(dict(candidate=name,split=split,macro_f1=z['macro_f1'],accuracy=z['accuracy'],**z['declining']))
    pd.DataFrame(comparison).to_csv(HERE/'candidate_comparison.csv',index=False)
    full[full.candidate.isin(selected.values())].to_csv(HERE/'selected_predictions.csv',index=False)
    (HERE/'metrics.json').write_text(json.dumps({'coverage':coverage,'candidates':len(comparison)//2,'results':summary},indent=2))
    print(json.dumps({'coverage':coverage,'results':summary},indent=2),flush=True)

if __name__=='__main__':
    with threadpool_limits(limits=2):run()
