"""Frozen menu: assess whether newly available PyPI features improve the v32 baseline.
Select only on 2024-25; 2026 is retrospective, not virgin independent data.
Uncovered rows retain v32. A package-download outcome is a separate target.
"""
from pathlib import Path
import sys,json,importlib.util
import pandas as pd,numpy as np
from threadpoolctl import threadpool_limits
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('v38',HERE.parent/'model-community-v38/backtest.py')
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
L=b.L; K=b.K

def evaluate(features):
    truth=pd.read_csv(HERE.parent/'decline-v33/historical_evaluation.csv')[K+['status','observed']]
    new=[c for c in features if c.startswith('pypi_')]
    models=['lr0.3','ridge10','hgb','cb3']
    out=[];coverage=[]
    for year in (2024,2025,2026):
        d=b.m.known_rows(year).merge(features[features.source_year.lt(year)],on=b.m.b.KEYS,how='left',validate='1:1')
        d['label']=np.where(d.growth<-.1,L[0],np.where(d.growth>.1,L[2],L[1]))
        train=d[d.target_year.lt(year)&d.growth.notna()&d.pypi_rel.notna()]
        cur=d[d.target_year.eq(year)].merge(truth,on=K,how='inner',validate='1:1')
        ix=cur.pypi_rel.notna(); cc=cur[ix]; n=int(ix.sum()); positives=int(cc.observed.eq(L[0]).sum())
        coverage.append(dict(year=year,n=len(cur),covered=n,covered_declines=positives,train=len(train)))
        for model in models:
            for family,cols in [('survey',b.BASE),('pypi',b.BASE+new)]:
                prob=b.fit(train,cc,cols,model)
                for blend in (0,.5):
                    pred=cur.status.copy()
                    baseline=np.eye(3)[pd.Categorical(cc.status,categories=L).codes]
                    pred.loc[ix]=L[((1-blend)*prob+blend*baseline).argmax(axis=1)]
                    out.append(cur[K+['observed','status']].assign(prediction=pred,covered=ix,candidate=f'{family}-{model}-{blend}'))
        # A fixed independently interpretable signal, no threshold search.
        for typ in ['union','agreement']:
            pred=cur.status.copy()
            package_decline=cur.pypi_med.lt(np.log(.9))
            if typ=='union':pred.loc[ix&package_decline]=L[0]
            else:pred.loc[ix&~package_decline&cur.status.eq(L[0])]=L[1]
            out.append(cur[K+['observed','status']].assign(prediction=pred,covered=ix,candidate=typ))
    a=pd.concat(out,ignore_index=True);assert a.groupby('candidate').size().eq(437).all()
    results=[];selection=[]
    for name,g in a.groupby('candidate'):
        dv=g[g.target_year<2026];te=g[g.target_year==2026]
        for split,s in [('development',dv),('test_2026',te),('all',g)]:
            x=b.metric(s,s.prediction);results.append(dict(candidate=name,split=split,macro_f1=x['macro_f1'],accuracy=x['accuracy'],**x['declining']))
        m=b.metric(dv,dv.prediction);v=m['declining'];selection.append((.5*m['macro_f1']+.5*min(v['precision'],v['recall']),name))
    choice={f:max((v,n) for v,n in selection if n.startswith(f))[1] for f in ('survey','pypi','union','agreement')};choice['overall']=max(selection)[1]
    metrics={}
    for family,name in choice.items():
        g=a[a.candidate.eq(name)];metrics[family]={'candidate':name}
        for label,s in [('development',g[g.target_year<2026]),('test_2026',g[g.target_year==2026]),('all',g),('covered_2026',g[(g.target_year==2026)&g.covered])]:
            metrics[family][label]={'v32':b.metric(s,s.status),'candidate':b.metric(s,s.prediction)}
    pd.DataFrame(results).to_csv(HERE/'candidate_comparison.csv',index=False)
    return dict(coverage=coverage,selected=choice,metrics=metrics)

def package_target(features):
    """Independent source's own annual relative download-share change; not SO or vacancy demand."""
    keys=['category','skill','source_year']; other=features[keys+['pypi_rel']].rename(columns={'pypi_rel':'future_log'})
    other.source_year-=1
    d=features.merge(other,on=keys,validate='1:1');d['growth']=np.expm1(d.future_log);d['label']=np.where(d.growth<-.1,L[0],np.where(d.growth>.1,L[2],L[1]));d['observed']=d.label
    cols=[c for c in d if c.startswith('pypi_')]
    train=d[d.source_year<2024];dev=d[d.source_year==2024];test=d[d.source_year==2025]
    # fixed model selection on 2025, then refit with labels available before 2026
    models=['lr0.3','ridge10','hgb','cb3']; scores=[]
    for model in models:
        p=L[b.fit(train,dev,cols,model).argmax(axis=1)];x=b.metric(dev,p);v=x['declining'];scores.append((.5*x['macro_f1']+.5*min(v['precision'],v['recall']),model))
    best=max(scores)[1];p=L[b.fit(d[d.source_year<2025],test,cols,best).argmax(axis=1)]
    pers=np.where(test.pypi_rel<np.log(.9),L[0],np.where(test.pypi_rel>np.log(1.1),L[2],L[1]))
    return dict(candidate=best,test_2026=b.metric(test,p),persistence=b.metric(test,pers))

if __name__=='__main__':
    features=pd.read_csv(sys.argv[1])
    with threadpool_limits(limits=2): result=evaluate(features);result['separate_pypi_target']=package_target(features)
    (HERE/'metrics.json').write_text(json.dumps(result,indent=2)); print(json.dumps(result['coverage'],indent=2));print(json.dumps(result['selected'],indent=2)); print(json.dumps(result['metrics']['overall'],indent=2)); print(json.dumps(result['separate_pypi_target'],indent=2))
