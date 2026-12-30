"""Hierarchical group shift + skill-specific log-growth residual."""
from pathlib import Path
import argparse, sys
sys.path.insert(0,str(Path.cwd()))
import numpy as np,pandas as pd
from scipy.special import expit
from sklearn.linear_model import Ridge, HuberRegressor
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from catboost import CatBoostRegressor
from threadpoolctl import threadpool_limits
from ML import decline_risk_v33 as m
parser=argparse.ArgumentParser();parser.add_argument('--work-dir',type=Path,required=True);args=parser.parse_args()
K=m.KEY
d=pd.read_pickle(args.work_dir/'v34_enriched.pkl')
truth=pd.read_csv('experiments/decline-v33/historical_evaluation.csv')[K+['status','observed']]
d['cat_shift_actual']=d.groupby(['target_year','category']).log_growth.transform('median')
d['residual']=d.log_growth-d.cat_shift_actual
cats=['cat_total_adopt','cat_total_want','cat_items','cat_median_loyalty','cat_median_prev','cat_median_gap','cat_gap','cat_prior_growth','cat_prior_decline','cat_prior_rise','cat_hist_shift','cat_hist_shift_sd','cat_hist_growth_change','log_answered_delta','cat_total_adopt_delta','cat_items_delta','cat_median_loyalty_delta']
compact=['logshare','gap','balance','loyalty','prev','long','delta','annual','half','quarter','recent','intentGrowth','new_interest','hist_plan_adjusted','hist_decline','geo_weighted','cat_want_adopt_log','cat_gap','cat_median_prev','plan_pred_shrunk','growth_trend_shrunk','skill_hist_ema','market_shift_prev','plan_against_cat']
sets={'compact':compact,'full':m.BASIC+m.HIST+compact,'external':compact+[c for c in d if c.startswith('gh_')]}
for k,v in sets.items():sets[k]=list(dict.fromkeys(v))
def model(name):
 imp=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True)
 if name=='ridge':return make_pipeline(imp,StandardScaler(),Ridge(alpha=15))
 if name=='huber':return make_pipeline(imp,StandardScaler(),HuberRegressor(alpha=1,max_iter=500))
 if name=='extra':return make_pipeline(imp,ExtraTreesRegressor(n_estimators=180,min_samples_leaf=8,random_state=42,n_jobs=2))
 if name=='forest':return make_pipeline(imp,RandomForestRegressor(n_estimators=180,min_samples_leaf=8,random_state=42,n_jobs=2))
 return CatBoostRegressor(iterations=200,depth=3,learning_rate=.05,verbose=False,thread_count=2,random_seed=42,allow_writing_files=False,loss_function='MAE')
rows=[]
with threadpool_limits(limits=2):
 for year in (2024,2025,2026):
  train=d.loc[d.target_year.lt(year)&d.target_year.ge(2019)&d.growth.notna()].copy()
  cur=d.loc[d.target_year.eq(year)].copy()
  # Each category/year counts once, not once per skill.
  trcat=train.groupby(['target_year','category'])[cats+['cat_shift_actual']].median().reset_index()
  cucat=cur.groupby(['target_year','category'])[cats].median().reset_index()
  cols=[x for x in cats if trcat[x].notna().any()]
  shift_model=model('ridge');shift_model.fit(trcat[cols],trcat.cat_shift_actual)
  cucat['ridge']=shift_model.predict(cucat[cols])
  cucat['zero']=0.
  cucat['persistence']=cucat.cat_hist_shift.fillna(0)
  cucat['shrinkage']=.5*cucat.ridge+.25*cucat.persistence
  cur=cur.merge(cucat[['target_year','category','ridge','zero','persistence','shrinkage']],on=['target_year','category'],validate='many_to_one')
  for group,features in sets.items():
   f=[c for c in features if c in train and train[c].notna().any()]
   for name in ('ridge','extra','forest','cat'):
    est=model(name);est.fit(train[f],train.residual.clip(-.7,.7));res=est.predict(cur[f])
    for sh in ('ridge','zero','persistence','shrinkage'):
     p=np.clip(res+cur[sh].to_numpy(),-2,2)
     panel=cur[K].assign(p0=p,p1=p,p2=p).merge(truth,on=K,validate='1:1')
     rows.append(panel.assign(candidate='hier_'+group+'_'+name+'_'+sh,reg=True))
  print(year,'done',flush=True)
pd.concat(rows,ignore_index=True).to_csv(args.work_dir/'v34_quality_predictions_hier.csv',index=False)
