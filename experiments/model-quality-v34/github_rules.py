import argparse
from pathlib import Path
import pandas as pd,numpy as np
parser=argparse.ArgumentParser();parser.add_argument("--work-dir",type=Path,required=True);args=parser.parse_args()
from sklearn.metrics import f1_score
a=pd.read_csv('experiments/decline-v33/historical_evaluation.csv');g=pd.read_csv(Path(__file__).parent/'github_multiquarter.csv');g['target_year']=g.source_year+1
d=a.merge(g,on=['target_year','category','skill'],how='left',validate='1:1')
labels=['DECLINING','STABLE','RISING'];y=pd.Categorical(d.observed,categories=labels).codes;v=pd.Categorical(d.status,categories=labels).codes
dev=d.target_year.lt(2026).values;tst=~dev
def stat(ys,ps):
 tp=int(((ys==0)&(ps==0)).sum());fp=int(((ys!=0)&(ps==0)).sum());fn=int(((ys==0)&(ps!=0)).sum());return dict(found=tp,false=fp,missed=fn,precision=tp/max(1,tp+fp),recall=tp/max(1,tp+fn),macro=f1_score(ys,ps,labels=[0,1,2],average='macro',zero_division=0))
base=stat(y[dev],v[dev]);print('base',base,stat(y[tst],v[tst]));options=[];p=d.monitor_score.to_numpy()
for pref in ['gh_q1','gh_latest']:
 for f in ['weighted','median']:
  x=d[pref+'_'+f].to_numpy();fall=d[pref+'_fall'].to_numpy();n=d[pref+'_n'].to_numpy()
  for min_n in [5,15,30]:
   valid=np.isfinite(x)&np.isfinite(fall)&(n>=min_n)
   for add in [-.03,-.05,-.10,-.15,-.20]:
    for freq in [.55,.65,.75]:
     for veto in [.03,.05,.10,.15]:
      for risk in [.3,.45,.6]:
       pred=v.copy()
       pred[(v!=0)&valid&(x<=add)&(fall>=freq)&(p>=risk)]=0
       pred[(v==0)&valid&(x>=veto)&(fall<=.4)&(p<.5)]=1
       m=stat(y[dev],pred[dev])
       if m['found']<base['found'] or m['false']>base['false'] or m['macro']<base['macro']:continue
       score=.5*m['macro']+.25*min(m['precision'],m['recall'])+.25*2*m['precision']*m['recall']/max(1e-12,m['precision']+m['recall'])
       options.append((score,(pref,f,min_n,add,freq,veto,risk),m,stat(y[tst],pred[tst]),stat(y,pred),pred))
options.sort(reverse=True,key=lambda x:x[0]);
for row in options[:5]: print(row[:5])
best=options[0];d[['target_year','category','skill','status','observed']].assign(candidate_prediction=np.array(labels)[best[-1]]).to_csv(args.work_dir/'v34_github_rule_selected.csv',index=False)
