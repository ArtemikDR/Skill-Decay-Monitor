"""Cross-sectional rank and annual-regime forecasts, using only earlier outcomes."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import f1_score, accuracy_score
from threadpoolctl import threadpool_limits
from ML import decline_risk_v33 as m

HERE = Path(__file__).resolve().parent
K = m.KEY
GROUP = ['target_year', 'category']
LABELS = np.array(['DECLINING', 'STABLE', 'RISING'])
Q = np.array([.02,.1,.25,.5,.75,.9,.98])
FEATURES = ['gap','loyalty','balance','logshare','prev','long','delta','intentGrowth','new_interest',
            'hist_plan_adjusted','hist_growth','hist_decline','retain_rate','geo_weighted',
            'annual','half','quarter','recent','log_answered','se']

def classify(pred):
    return np.where(pred < np.log(.9), 'DECLINING',np.where(pred > np.log(1.1),'RISING','STABLE'))

def metric(a, pred):
    y = a.observed
    out = {'n':len(a), 'macro_f1':f1_score(y,pred,labels=LABELS,average='macro',zero_division=0),
           'accuracy':accuracy_score(y,pred)}
    for label in LABELS:
        out[label.lower()] = m.metrics(y.eq(label),np.asarray(pred)==label)
    return out

def group_predict(train, current, group_history, method):
    """Quantiles of log growth predicted from past category/year distributions."""
    cols = ['q'+str(i) for i in range(len(Q))]
    out = {}
    for cat in current.category.unique():
        h = group_history[group_history.category==cat].sort_values('target_year')
        allh = group_history.sort_values('target_year')
        baseline = h[cols].median().to_numpy() if len(h) else allh[cols].median().to_numpy()
        if method=='zero':
            qs = baseline - baseline[3]
        elif method=='historical':
            qs = baseline
        elif method=='recent':
            recent = h.tail(2)[cols].mean().to_numpy() if len(h) else baseline
            qs = .5*baseline + .5*recent
        elif method=='ridge':
            # Small group regression: no future realized category growth is available.
            c = current[current.category==cat]
            meta = ['gap','loyalty','prev','long','annual','log_answered']
            gtrain = train.groupby(GROUP)[meta].median().reset_index().merge(group_history,on=GROUP)
            x = c[meta].median().to_frame().T
            model = make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),StandardScaler(),Ridge(alpha=30))
            model.fit(gtrain[meta],gtrain[cols])
            forecast = model.predict(x)[0]
            qs = .5*baseline+.5*forecast
        else: raise ValueError(method)
        out[cat] = np.maximum.accumulate(qs.astype(float))
    return out

def run():
    frame = m.known_rows(2027)
    ex = pd.read_csv(HERE.parent/'model-quality-v34/github_features_selected.csv')
    extcols = [c for c in ex if c not in m.b.KEYS and pd.api.types.is_numeric_dtype(ex[c])]
    frame = frame.merge(ex[m.b.KEYS+extcols],on=m.b.KEYS,how='left',validate='1:1')
    cols = FEATURES+extcols
    # Ranks based on all technologies known at the forecast date (not final availability).
    for f in cols:
        frame['rank_'+f] = frame.groupby(GROUP)[f].rank(pct=True)
    frame['log_growth'] = np.log1p(frame.growth)
    truth = pd.read_csv(HERE.parent/'decline-v33/historical_evaluation.csv')[K+['status','observed']]
    results=[]; oracle=[]; diagnostics=[]
    for year in (2024,2025,2026):
        train=frame[frame.target_year.lt(year)&frame.target_year.ge(2019)&frame.log_growth.notna()].copy()
        current=frame[frame.target_year.eq(year)].copy()
        train['target_rank']=train.groupby(GROUP).log_growth.rank(pct=True)
        history=train.groupby(GROUP).log_growth.quantile(Q).unstack().reset_index()
        history.columns=GROUP+['q'+str(i) for i in range(len(Q))]
        sizes=train.groupby(GROUP).size().rename('n').reset_index()
        history=history.merge(sizes,on=GROUP).query('n>=8')
        for feature_set, fs in [('survey',FEATURES),('survey_github',cols)]:
            rankcols=['rank_'+f for f in fs if train['rank_'+f].notna().any()]
            xtrain=train[rankcols].fillna(.5).to_numpy(); xtest=current[rankcols].fillna(.5).to_numpy()
            scores={}
            # Fit to relative outcomes, not pooled absolute year labels.
            scores['ridge_rank']=Ridge(alpha=10).fit(xtrain,train.target_rank).predict(xtest)
            scores['forest_rank']=ExtraTreesRegressor(n_estimators=300,min_samples_leaf=8,random_state=42,n_jobs=2).fit(xtrain,train.target_rank).predict(xtest)
            # Pair comparisons differ only within the same year/category. Each group contributes equally.
            rng=np.random.default_rng(42); pairs=[]; labels=[]; weights=[]
            train=train.reset_index(drop=True)
            for _,g in train.groupby(GROUP):
                ix=g.index.to_numpy()
                if len(ix)<8: continue
                a,b=np.triu_indices(len(ix),1)
                if len(a)>2500:
                    take=rng.choice(len(a),2500,replace=False); a,b=a[take],b[take]
                delta=g.log_growth.to_numpy()[a]-g.log_growth.to_numpy()[b]
                valid=np.abs(delta)>.02
                if not valid.any(): continue
                dif=xtrain[ix[a[valid]]]-xtrain[ix[b[valid]]]
                ys=delta[valid]>0
                pairs.extend([dif,-dif]); labels.extend([ys,~ys]); weights.extend([np.full(len(ys),1/len(ys))]*2)
            X=np.concatenate(pairs);Y=np.concatenate(labels);W=np.concatenate(weights);W*=len(W)/W.sum()
            model=LogisticRegression(C=.1,max_iter=500,fit_intercept=False).fit(X,Y,sample_weight=W)
            scores['pairwise_rank']=model.decision_function(xtest)
            for model_name,score in scores.items():
                current['score']=score
                # Convert to within-group midrank; not calibrated probability.
                current['percentile']=current.groupby(GROUP).score.rank(method='average',pct=True) - .5/current.groupby(GROUP).score.transform('size')
                for regime in ('zero','historical','recent','ridge'):
                    qs=group_predict(train,current,history,regime)
                    pred=np.array([np.interp(p,Q,qs[cat]) for p,cat in zip(current.percentile,current.category)])
                    joined=current[K].assign(estimate=pred,prediction=classify(pred)).merge(truth,on=K,validate='1:1')
                    results.append(joined.assign(candidate=feature_set+'_'+model_name+'_'+regime))
                # Diagnostic upper bound using actual group quantiles, explicitly forbidden at inference.
                eligible=current.merge(truth,on=K,validate='1:1')
                # Percentile rank discrimination is informative independently of annual offset.
                eligible['rank_actual']=eligible.groupby(GROUP).log_growth.rank(pct=True)
                diagnostics.append({'year':year,'feature_set':feature_set,'rank_model':model_name,'spearman':spearmanr(eligible.percentile,eligible.rank_actual).statistic})
                known=eligible.groupby(GROUP).log_growth.quantile(Q).unstack()
                pred=np.array([np.interp(p,Q,known.loc[(year,cat)]) for p,cat in zip(eligible.percentile,eligible.category)])
                oracle.append(eligible[K+['status','observed']].assign(estimate=pred,prediction=classify(pred),candidate=feature_set+'_'+model_name))
        print('finished',year,flush=True)
    p=pd.concat(results,ignore_index=True); o=pd.concat(oracle,ignore_index=True)
    assert p.groupby('candidate').size().eq(437).all()
    rows=[]
    for name,g in p.groupby('candidate'):
        d=metric(g[g.target_year<2026],g.loc[g.target_year<2026,'prediction'])
        r=d['declining']; score=.5*d['macro_f1']+.5*min(r['precision'],r['recall'])
        rows.append((score,name))
    selected=max(rows)[1]
    result={'selected':selected,'candidates':len(rows),'metrics':{},'oracle_diagnostic':{},'rank_diagnostics':diagnostics}
    best=p[p.candidate==selected]
    for name,g in [('dev',best[best.target_year<2026]),('test',best[best.target_year==2026]),('all',best)]+[(str(y),g) for y,g in best.groupby('target_year')]:
        result['metrics'][name]={'v36':metric(g,g.prediction),'v32':metric(g,g.status)}
    o=o[o.candidate==selected.rsplit('_',1)[0]]
    result['oracle_diagnostic']['test']=metric(o[o.target_year==2026],o.loc[o.target_year==2026,'prediction'])
    import json
    (HERE/'metrics.json').write_text(json.dumps(result,indent=2))
    best.to_csv(HERE/'selected_predictions.csv',index=False)
    summary=[]
    for name,g in p.groupby('candidate'):
        for split,s in [('development',g[g.target_year<2026]),('test_2026',g[g.target_year==2026])]:
            r=metric(s,s.prediction);z=r['declining']
            summary.append(dict(candidate=name,split=split,macro_f1=r['macro_f1'],accuracy=r['accuracy'],**z))
    pd.DataFrame(summary).to_csv(HERE/'candidate_comparison.csv',index=False)
    print(json.dumps(result['metrics'],indent=2),flush=True)

if __name__=='__main__':
    with threadpool_limits(limits=2):
        run()
