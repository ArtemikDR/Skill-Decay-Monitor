import argparse,os,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import numpy as np,pandas as pd
from ML import decline_risk_v33 as m
from sklearn.ensemble import RandomForestClassifier,ExtraTreesClassifier,HistGradientBoostingClassifier,RandomForestRegressor,ExtraTreesRegressor,HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression,Ridge,HuberRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import f1_score,accuracy_score
from catboost import CatBoostClassifier,CatBoostRegressor
from threadpoolctl import threadpool_limits

parser=argparse.ArgumentParser()
parser.add_argument("--work-dir",type=Path,required=True)
parser.add_argument("--external",type=Path)
args=parser.parse_args()
args.work_dir.mkdir(parents=True,exist_ok=True)
labels=np.array(['DECLINING','STABLE','RISING'])
K=m.KEY
cache=args.work_dir/'v34_frame.pkl'
if cache.exists(): d=pd.read_pickle(cache)
else:
 d=m.known_rows(2027)
 d.to_pickle(cache)
truth=pd.read_csv('experiments/decline-v33/historical_evaluation.csv')[K+['status','observed']]
d['label']=np.select([d.growth.lt(-.1),d.growth.gt(.1)], [0,2],default=1)
d['log_growth']=np.log1p(d.growth)
# Features derived without future outcomes; all group transforms by same source-year.
g=d.groupby(['source_year','category'])
d['cat_total_adopt']=g.adoption.transform('sum')
d['cat_total_want']=g.wanted.transform('sum')
d['cat_items']=g.skill.transform('count')
d['cat_median_loyalty']=g.loyalty.transform('median')
d['cat_median_prev']=g.prev.transform('median')
d['cat_median_gap']=g.gap.transform('median')
d['cat_share']=d.adoption/d.cat_total_adopt
d['cat_wantshare']=d.wanted/d.cat_total_want
d['cat_want_adopt_log']=np.log(d.cat_wantshare/d.cat_share)
d['cat_gap']=np.log(d.cat_total_want/d.cat_total_adopt)
d['plan_gap_calibrated']=d.gap-d.hist_residual.fillna(0)
# Year and category shifts in number of respondents/covered technology options
cols=['cat_total_adopt','cat_total_want','cat_items','log_answered','cat_median_loyalty']
old=d[m.b.KEYS+cols].copy();old.source_year+=1
old=old.rename(columns={c:c+'_prevwave' for c in cols})
d=d.merge(old,on=m.b.KEYS,how='left',validate='1:1')
for c in cols:
 d[c+'_delta']=np.log(d[c]/d[c+'_prevwave']) if c!='log_answered' else d[c]-d[c+'_prevwave']
d['market_shift_prev']=d.prev-d.cat_median_prev
d['plan_against_cat']=d.gap-d.cat_median_gap
d['two_year_accel']=2*(d.prev-d.long)
# Empirical skill and category prior based only on outcomes that already happened.
extra=['past_rise','past_stable','cat_prior_decline','cat_prior_rise','cat_prior_stable','cat_prior_growth','cat_prior_resid','plan_bias_shrunk','plan_pred_shrunk','growth_trend_shrunk','prior_sd','prior_count','cat_hist_shift','cat_hist_shift_sd','cat_hist_growth_change','skill_hist_ema','skill_hist_ema2','skill_last2_slope']
d=pd.concat([d,pd.DataFrame(np.nan,index=d.index,columns=extra)],axis=1)
observed=d[d.growth.notna()].copy()
for i,row in d.iterrows():
 hist=observed.loc[observed.target_year<=row.source_year]
 skill=hist.loc[hist.category.eq(row.category)&hist.skill.eq(row.skill)].sort_values('target_year')
 cat=hist.loc[hist.category.eq(row.category)]
 if len(cat):
  cs=cat.groupby('target_year').log_growth.median().sort_index()
  c2=cat.loc[cat.target_year.ge(row.source_year-2)]
  residual=np.log(c2.wanted/c2.adoption_next).dropna()
  n=len(c2);u=skill if len(skill) else None
  d.loc[i,['cat_prior_decline','cat_prior_rise','cat_prior_stable','cat_prior_growth','cat_prior_resid','cat_hist_shift','cat_hist_shift_sd']]=[
   (c2.label.eq(0).sum()+1)/(n+3),(c2.label.eq(2).sum()+1)/(n+3),(c2.label.eq(1).sum()+1)/(n+3),c2.log_growth.median(),residual.median(),cs.iloc[-1],cs.std()]
  if len(cs)>1:d.loc[i,'cat_hist_growth_change']=cs.iloc[-1]-cs.iloc[-2]
  nskill=len(skill);sprior=(nskill/(nskill+3))
  sr=np.log(skill.wanted/skill.adoption_next).dropna()
  cmed=residual.median()
  bias=(sprior*sr.median()+(1-sprior)*cmed) if len(sr) else cmed
  gr=(sprior*skill.log_growth.median()+(1-sprior)*c2.log_growth.median()) if nskill else c2.log_growth.median()
  d.loc[i,['past_rise','past_stable','plan_bias_shrunk','plan_pred_shrunk','growth_trend_shrunk','prior_sd','prior_count']]=[
    (skill.label.eq(2).sum()+1)/(nskill+3),(skill.label.eq(1).sum()+1)/(nskill+3),bias,row.gap-bias,gr,skill.log_growth.std(),nskill]
  if nskill:
   vals=skill.log_growth.to_numpy()
   d.loc[i,'skill_hist_ema']=np.average(vals,weights=np.power(.7,np.arange(nskill-1,-1,-1)))
   d.loc[i,'skill_hist_ema2']=np.average(vals,weights=np.power(.4,np.arange(nskill-1,-1,-1)))
   if nskill>1:d.loc[i,'skill_last2_slope']=vals[-1]-vals[-2]
d=d.replace([np.inf,-np.inf],np.nan)
base=m.BASIC+m.HIST
new=['cat_total_adopt','cat_total_want','cat_items','cat_median_loyalty','cat_median_prev','cat_median_gap','cat_share','cat_wantshare','cat_want_adopt_log','cat_gap','plan_gap_calibrated','market_shift_prev','plan_against_cat','two_year_accel']+[c+'_delta' for c in cols]+extra
relative=[c for c in d if c.endswith('_rel')]+['category'+c for c in m.b.ALL]+['devcategory'+c for c in m.b.ALL]
# Features explicitly separated into old and new families for ablation.
sets={'base':base,'new':base+new,'relative-new':base+new+relative+[c for c in d if c.startswith('is_')],
      'compact':['logshare','gap','balance','loyalty','prev','long','delta','annual','half','quarter','recent','intentGrowth','new_interest','hist_plan_adjusted','hist_decline','geo_weighted','cat_want_adopt_log','cat_gap','cat_median_prev','plan_pred_shrunk','growth_trend_shrunk','skill_hist_ema','cat_prior_growth','cat_prior_decline','cat_prior_rise','cat_prior_stable','cat_hist_shift','cat_hist_shift_sd','log_answered_delta']}
for k,v in sets.items(): sets[k]=list(dict.fromkeys(v))
# External data will be added to separate family, not silently imputed as zero.
if args.external:
 ex=pd.read_csv(args.external)
 excols=[c for c in ex if c not in m.b.KEYS and pd.api.types.is_numeric_dtype(ex[c])]
 d=d.merge(ex[m.b.KEYS+excols],on=m.b.KEYS,how='left',validate='1:1')
 sets={'external-compact':sets['compact']+excols,'external-new':sets['new']+excols}
print('features',[(k,len(v)) for k,v in sets.items()],flush=True)
d.to_pickle(args.work_dir/'v34_enriched.pkl')
def model_desc(name):
 balance='balanced' if name.endswith('b') else None
 imp=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True)
 if name.startswith('lr'):
  c=float(name[2:-1]);return make_pipeline(imp,StandardScaler(),LogisticRegression(C=c,class_weight=balance,max_iter=1000,random_state=42)),False
 if name.startswith('rf'):
  leaf=int(name[2:-1]);return make_pipeline(imp,RandomForestClassifier(n_estimators=200,min_samples_leaf=leaf,class_weight=balance,random_state=42,n_jobs=2)),False
 if name.startswith('et'):
  leaf=int(name[2:-1]);return make_pipeline(imp,ExtraTreesClassifier(n_estimators=200,min_samples_leaf=leaf,class_weight=balance,random_state=42,n_jobs=2)),False
 if name.startswith('cb'):
  depth=int(name[2:-1]);return CatBoostClassifier(iterations=200,depth=depth,learning_rate=.05,auto_class_weights='Balanced' if balance else None,verbose=False,thread_count=2,random_seed=42,allow_writing_files=False),False
 if name.startswith('hgb'):
  leaf=int(name[3:-1]);return HistGradientBoostingClassifier(max_depth=3,min_samples_leaf=leaf,max_iter=120,learning_rate=.06,class_weight=balance,random_state=42),False
 if name.startswith('ridge'):
  return make_pipeline(imp,StandardScaler(),Ridge(alpha=float(name[5:]))),True
 if name.startswith('huber'):
  return make_pipeline(imp,StandardScaler(),HuberRegressor(alpha=.5,max_iter=300)),True
 if name.startswith('rfr'):
  return make_pipeline(imp,RandomForestRegressor(n_estimators=200,min_samples_leaf=12,random_state=42,n_jobs=2)),True
 if name.startswith('etr'):
  return make_pipeline(imp,ExtraTreesRegressor(n_estimators=200,min_samples_leaf=12,random_state=42,n_jobs=2)),True
 if name.startswith('cbr'):
  return CatBoostRegressor(iterations=200,depth=3,learning_rate=.05,verbose=False,thread_count=2,random_seed=42,allow_writing_files=False,loss_function='MAE'),True
 raise ValueError(name)
models=['lr0.03n','lr0.1b','lr1b','rf8n','rf8b','rf20b','et8n','et8b','et20b','cb3n','cb3b','cb5b','hgb12n','hgb12b','ridge5','ridge30','huber']
output=[]
def stats(y,p):
 return f1_score(y,p,average='macro',labels=[0,1,2],zero_division=0),accuracy_score(y,p),m.metrics(y==0,p==0)
with threadpool_limits(limits=2):
 for setname,features in sets.items():
  for name in models:
   scores=[]
   for year in (2024,2025,2026):
    train=d.loc[d.target_year.lt(year)&d.target_year.ge(2019)&d.growth.notna()]
    current=d.loc[d.target_year.eq(year)]
    f=[c for c in features if train[c].notna().any()]
    estimator,reg=model_desc(name)
    if reg:
     estimator.fit(train[f],train.log_growth.clip(-1,1))
     pred=estimator.predict(current[f]);p=np.column_stack([pred,pred,pred])
    else:
     estimator.fit(train[f],train.label);p=estimator.predict_proba(current[f])
    panel=current[K].assign(p0=p[:,0],p1=p[:,1],p2=p[:,2]).merge(truth,on=K,validate='1:1')
    scores.append(panel.assign(candidate=setname+'_'+name,reg=reg))
   a=pd.concat(scores,ignore_index=True);output.append(a)
   pd.concat(output,ignore_index=True).to_csv(args.work_dir/('v34_quality_predictions'+('_external' if args.external else '')+'.csv'),index=False)
   print(setname,name,'ok',flush=True)
