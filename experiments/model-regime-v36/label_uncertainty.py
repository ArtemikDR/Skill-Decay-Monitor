"""Diagnostic of survey label noise, not a way to redefine forecast accuracy."""
from pathlib import Path
import numpy as np
import pandas as pd
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
K=['category','skill']
d=pd.read_csv(HERE/'selected_predictions.csv')
waves=pd.concat([pd.read_csv(ROOT/'ML/data/v25/survey.csv'),
                 pd.read_csv(ROOT/'ML/data/v30_extra.csv').query("category == 'IDE'")],ignore_index=True)
assert not waves.duplicated(['source_year']+K).any()
cols=['source_year']+K+['adoption','log_mentions','log_answered']
w=waves[cols].copy()
w['n']=np.rint(np.expm1(w.log_answered)).astype(int)
w['m']=np.rint(np.expm1(w.log_mentions)).astype(int)
w=w[['source_year']+K+['adoption','m','n']]
assert np.allclose(w.m/w.n,w.adoption)
d=d.merge(w.rename(columns={'source_year':'target_year','adoption':'after','m':'m1','n':'n1'}),on=['target_year']+K,validate='1:1')
w.source_year+=1
d=d.merge(w.rename(columns={'source_year':'target_year','adoption':'before','m':'m0','n':'n0'}),on=['target_year']+K,validate='1:1')
d['growth']=d.after/d.before-1
assert len(d)==437
assert (np.where(d.growth<-.1,'DECLINING',np.where(d.growth>.1,'RISING','STABLE'))==d.observed).all()
rng=np.random.default_rng(42)
records=[]
for r in d.itertuples():
    b=rng.beta(r.m0+.5,r.n0-r.m0+.5,30000)
    a=rng.beta(r.m1+.5,r.n1-r.m1+.5,30000)
    ratio=a/b
    records.append((float((ratio<.9).mean()),float(((ratio>=.9)&(ratio<=1.1)).mean()),float((ratio>1.1).mean()),*np.quantile(ratio-1,[.025,.975])))
d[['p_decline','p_stable','p_rise','low95','high95']]=records
d['confidence_in_observed']=np.select([d.observed.eq('DECLINING'),d.observed.eq('STABLE')],[d.p_decline,d.p_stable],default=d.p_rise)
a={}
for name,g in [('all',d)]+[(str(year),q) for year,q in d.groupby('target_year')]:
    a[name]={}
    for label in ('DECLINING','STABLE','RISING'):
        subset=g[g.observed==label]
        high=subset[subset.confidence_in_observed>=.95]
        a[name][label]={'count':len(subset),'95pct_conditional_confidence':len(high),
                      'v32_correct':int(subset.status.eq(label).sum()),
                      'v32_correct_high_confidence':int(high.status.eq(label).sum()),
                      'v36_correct_high_confidence':int(high.prediction.eq(label).sum())}
(HERE/'uncertainty_summary.json').write_text(json.dumps(a,indent=2))
d.to_csv(HERE/'label_uncertainty.csv',index=False)
print(json.dumps(a,indent=2))
