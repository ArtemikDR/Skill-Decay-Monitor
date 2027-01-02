"""Independent proxy experiment adapting v35 demand-only feature design.
Target: monthly share of Telegram job posts; not HH vacancies. Missing skills
are censored at <5/week; retain ambiguous labels as unevaluable, not stable.
Model choices and train/dev/test chronology fixed before outcome measurement.
"""
import argparse,calendar,hashlib,json
from pathlib import Path
import pandas as pd,numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import f1_score
from threadpoolctl import threadpool_limits
labels=['DECLINING','STABLE','RISING']
features=['log_share','log_mentions','log_descriptions','growth1','growth2','growth3','reversion','volatility','standard_error','momentum_accel','count_growth1','market_growth1']

def build(d):
 d=d.copy();d['week']=pd.to_datetime(d.week)
 assert not d.duplicated(['week','dimension','value']).any()
 assert d.groupby('week').posts_in_week.nunique().max()==1
 den=d.groupby('week').posts_in_week.first().sort_index()
 weeks=pd.date_range('2018-01-01','2026-09-30',freq='W-MON')
 den=den.reindex(weeks); skills=d[d.dimension.eq('skill')].pivot(index='week',columns='value',values='posts').reindex(weeks)
 assert (skills.le(den,axis=0)|skills.isna()).all().all()
 lower=skills.fillna(0);upper=skills.where(skills.notna(),np.minimum(4,den.to_numpy())[:,None]+np.zeros(skills.shape))
 m=weeks.to_period('M'); counts=den.groupby(m).size();valid=den.groupby(m).count().eq(counts);D=den.groupby(m).sum().where(valid)
 lo=lower.groupby(m).sum().where(valid,axis=0);hi=upper.groupby(m).sum().where(valid,axis=0)
 lo=lo.stack().rename('lo');hi=hi.stack().rename('hi');x=pd.concat([lo,hi],axis=1).reset_index(names=['month','skill'])
 x['n']=x.month.map(D);x['rate_lo']=x.lo/x.n;x['rate_hi']=x.hi/x.n
 # Midpoint is a bounded feature estimate only, never substituted as ground truth.
 x['mid']=(x.lo+x.hi)/2; x['smooth_share']=(x.mid+.5)/(x.n+1);x['log_share']=np.log(x.smooth_share);x['log_mentions']=np.log1p(x.mid);x['log_descriptions']=np.log(x.n)
 x=x.sort_values(['skill','month']); g=x.groupby('skill',sort=False)
 for lag in (1,2,3): x[f'growth{lag}']=x.log_share-g.log_share.shift(lag)
 x['prior3']=g.log_share.transform(lambda a:a.shift(1).rolling(3,min_periods=2).mean());x['reversion']=x.log_share-x.prior3;x['volatility']=g.log_share.transform(lambda a:a.shift(1).rolling(3,min_periods=2).std())
 x['standard_error']=np.sqrt((1-x.smooth_share)/(x.n*x.smooth_share));x['momentum_accel']=2*x.growth1-x.growth2;x['count_growth1']=x.log_mentions-g.log_mentions.shift();x['market_growth1']=x.log_descriptions-g.log_descriptions.shift()
 x['next_month']=g.month.shift(-1);x['next_lo']=g.rate_lo.shift(-1);x['next_hi']=g.rate_hi.shift(-1)
 x['eligible']=(x.lo>=20)&(x.n>=500)&x.growth2.notna()&(x.next_month==x.month+1)
 minratio=x.next_lo/x.rate_hi;maxratio=x.next_hi/x.rate_lo.replace(0,np.nan)
 x['observed']=np.select([maxratio<.9,minratio>1.1,(minratio>=.9)&(maxratio<=1.1)],labels,default='UNRESOLVED')
 return x.replace([np.inf,-np.inf],np.nan)

def summary(a,p):
 a,p=np.asarray(a),np.asarray(p)
 if len(a)!=len(p) or not np.isin(a,labels).all() or not np.isin(p,labels+['ABSTAIN']).all():raise ValueError('invalid evaluation labels')
 counts={l:{'tp':int(((a==l)&(p==l)).sum()),'actual':int((a==l).sum()),'predicted':int((p==l).sum())} for l in labels}
 n=len(a);issued=int((p!='ABSTAIN').sum());t=counts['DECLINING'];tp=t['tp'];fp=t['predicted']-tp;fn=t['actual']-tp
 return {'n':int(n),'macro_f1':100*float(f1_score(a,p,labels=labels,average='macro',zero_division=0)),'accuracy':100*float(np.mean(a==p)) if n else 0.,'tp':tp,'fp':fp,'fn':fn,'precision':100*tp/max(1,tp+fp),'recall':100*tp/max(1,tp+fn),'classes':counts,'class_counts':{l:{'correct':c['tp'],'total':c['actual']} for l,c in counts.items()},'issued':issued,'abstained':int(n-issued),'coverage':100*issued/max(1,n)}

def apply_threshold(model,X,threshold):
 # Preserve exact legacy predictions at 0, including tie handling.
 if type(threshold) is not int or not 0<=threshold<=100:raise ValueError('threshold must be an integer 0..100')
 pred=np.asarray(model.predict(X)).reshape(-1).astype(object)
 if threshold==0:return pred
 prob=np.asarray(model.predict_proba(X),dtype=float)
 if (prob.ndim!=2 or len(prob)!=len(pred) or not np.isfinite(prob).all() or
     (prob<0).any() or (prob>1).any() or not np.allclose(prob.sum(axis=1),1) or
     not np.isin(pred,model.classes_).all()):raise ValueError('invalid class probabilities')
 confidence=prob.max(axis=1)
 return np.where(confidence+1e-12>=threshold/100,pred,'ABSTAIN')

def objective(s):
 p=s['tp']/max(1,s['tp']+s['fp']);r=s['tp']/max(1,s['tp']+s['fn']);return .5*s['macro_f1']/100+.25*min(p,r)+.25*2*p*r/max(1e-12,p+r)
def classifier(n):
 imp=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True)
 if n=='logistic':return make_pipeline(imp,StandardScaler(),LogisticRegression(C=.1,class_weight='balanced',max_iter=500))
 if n=='extra_trees':return make_pipeline(imp,ExtraTreesClassifier(n_estimators=160,min_samples_leaf=5,class_weight='balanced',random_state=42,n_jobs=2))
 if n=='catboost_balanced':
  from catboost import CatBoostClassifier
  return CatBoostClassifier(iterations=150,depth=3,learning_rate=.05,auto_class_weights='Balanced',verbose=False,thread_count=2,random_seed=42,allow_writing_files=False)
 raise ValueError(n)

def run(x,catboost,threshold=0):
 if type(threshold) is not int or not 0<=threshold<=100:raise ValueError("Invalid threshold")
 # Tune only 2024; final frozen method, walk-forward refitting on labels that precede issue.
 dev=pd.period_range('2024-01','2024-12',freq='M');test=pd.period_range('2025-01','2026-09',freq='M')
 choices=['all_stable','last_trend','trend3','revert3','logistic','extra_trees']+(['catboost_balanced'] if catboost else [])
 rows=[]
 for m in list(dev)+list(test):
  # Train only on closed outcomes as of previous month.
  train=x[x.eligible & x.observed.isin(labels) & (x.next_month<m)]
  future=x[x.eligible & (x.next_month==m)].copy()
  if len(train)<100 or future.empty: raise ValueError(f'not enough comparable cases {m}')
  assert train.next_month.max()<m
  for n in choices:
   if n=='all_stable': pred=np.repeat('STABLE',len(future))
   elif n in ('last_trend','trend3','revert3'):
    val={'last_trend':np.expm1(future.growth1.fillna(0)),'trend3':np.expm1(future.growth3.fillna(0)/3),'revert3':np.expm1(-future.reversion.fillna(0))}[n];pred=np.select([val<-.1,val>.1],['DECLINING','RISING'],'STABLE')
   else:
    model=classifier(n)
    with threadpool_limits(limits=2): model.fit(train[features],train.observed);pred=apply_threshold(model,future[features],threshold)
   rows.append(pd.DataFrame({'month':str(m),'period':'dev' if m in dev else 'test','candidate':n,'observed':future.observed.values,'predicted':pred}))
  print('evaluated month',m,'eligible',len(future),'confirmed',int(future.observed.isin(labels).sum()),flush=True)
 y=pd.concat(rows,ignore_index=True); res={}
 for n in choices:
  res[n]={}
  for p in ['dev','test']:
   z=y[(y.candidate==n)&(y.period==p)]; c=z[z.observed.isin(labels)]; s=summary(c.observed.to_numpy(),c.predicted.to_numpy());s['eligible']=len(z);s['unresolved']=len(z)-len(c);s['unresolved_alerts']=int(((z.observed=='UNRESOLVED')&(z.predicted=='DECLINING')).sum());s['threshold_applied']=threshold if n in ['logistic','extra_trees','catboost_balanced'] else None;res[n][p]=s
 pick=max(['logistic','extra_trees']+(['catboost_balanced'] if catboost else []),key=lambda n:(objective(res[n]['dev']),n))
 return {'selected':pick,'selection':'highest v35 objective dev 2024 among ML candidates, at specified confidence threshold; test not used for selection','threshold':threshold,'confidence':'maximum model class probability (not calibrated probability of skill decline); below threshold abstains, not STABLE','evaluation':'exploratory fixed historical temporal test; repeated threshold choices on visible test are not independent validation','dev_period':'2024','test_period':'2025-01–2026-09','all':res,'target':'monthly share of Telegram job posts, not unique Russian vacancies; thresholds +/-10%; unresolved censoring excluded only from scored outcomes','limitations':['source coverage changes, no channel strata or vacancy IDs','historical extraction retrospective, not point-in-time proof','missing skill weekly count range 0–4; no imputed labels','no salary or region features, pooled-only'], 'data_rows':51170}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('output');p.add_argument('--catboost',action='store_true');p.add_argument('--threshold',type=int,choices=range(101),default=0);a=p.parse_args();b=Path(a.input).read_bytes();assert hashlib.sha256(b).hexdigest()=='c3477f9a42a4ea24d22a181fc5e097340960a7c4ffdbd091d6c8ff61f16a5612';d=pd.read_parquet(a.input);x=build(d);r=run(x,a.catboost,a.threshold);r['source_sha256']=hashlib.sha256(b).hexdigest();r['source_revision']='c522c3654cdf9dbef49b8095bc5344447dc3234f';Path(a.output).write_text(json.dumps(r,indent=2,ensure_ascii=False));print('RESULT',json.dumps({'selected':r['selected'],'metrics':r['all'][r['selected']]},ensure_ascii=False),flush=True)
