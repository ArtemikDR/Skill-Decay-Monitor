import argparse
from pathlib import Path
import pandas as pd,numpy as np,glob
parser=argparse.ArgumentParser();parser.add_argument("--work-dir",type=Path,required=True);args=parser.parse_args()
from sklearn.metrics import f1_score
from scipy.special import expit
LABELS=np.array(['DECLINING','STABLE','RISING']);K=['target_year','category','skill']
d=pd.concat([pd.read_csv(x) for x in glob.glob(str(args.work_dir/'v34_quality_predictions*.csv'))]); sizes=d.groupby('candidate').size();d=d[d.candidate.isin(sizes[sizes.eq(437)].index)]
piv=d.pivot(index=K+['status','observed'],columns='candidate',values=['p0','p1','p2'])
a=piv.index.to_frame(index=False);y=pd.Categorical(a.observed,categories=LABELS).codes;v=pd.Categorical(a.status,categories=LABELS).codes;dev=a.target_year.lt(2026).values;tst=~dev
def stats(ys,ps):
 tp=int(((ys==0)&(ps==0)).sum());fp=int(((ys!=0)&(ps==0)).sum());fn=int(((ys==0)&(ps!=0)).sum());p=tp/max(1,tp+fp);r=tp/max(1,tp+fn)
 f=f1_score(ys,ps,labels=[0,1,2],average='macro',zero_division=0);return {'found':tp,'false':fp,'missed':fn,'precision':p,'recall':r,'macro':f}
def score(m):
 return .5*m['macro']+.25*min(m['precision'],m['recall'])+.25*(2*m['precision']*m['recall']/max(1e-12,m['precision']+m['recall']))
P={}
for name,rows in d.groupby('candidate'):
 mat=piv.loc[:,[('p0',name),('p1',name),('p2',name)]].to_numpy()
 if rows.reg.iloc[0]:
  p=mat[:,0];lo=expit((np.log(.9)-p)/.1);hi=expit((p-np.log(1.1))/.1);mat=np.column_stack([lo,1-lo-hi,hi])
 P[name]=mat
for key,keys in {'mean-all':list(P),'mean-all-classifier':[n for n in P if not any(x in n for x in ('ridge','huber'))],'mean-external':[n for n in P if n.startswith('external')]}.items():
 if keys:P[key]=np.mean([P[n] for n in keys],axis=0)
# We also evaluate v33 independent binary screening scores, preserving v32 as fallback.
old=pd.read_csv('experiments/decline-v33/historical_evaluation.csv').set_index(K).reindex(pd.MultiIndex.from_frame(a[K])).reset_index()
for c in ['monitor_score','screen_score','stress_score','all_catch_score']:
 q=old[c].to_numpy();P['v33_'+c]=np.column_stack([q,(1-q)*.7,(1-q)*.3])
base=stats(y[dev],v[dev]);print('base',base,stats(y[tst],v[tst]))
res=[]; preds={}
for name,mat in P.items():
 p0=mat[:,0]; second=np.argmax(mat[:,1:],axis=1)+1
 for veto in [0,.10,.20,.25,.30,.35,.40,.45,.50,.55]:
  for add in [.30,.35,.40,.45,.50,.55,.60,.65,.70,.75,.80,1.01]:
   if veto>=add:continue
   pr=v.copy();pr[(v==0)&(p0<veto)]=second[(v==0)&(p0<veto)];pr[(v!=0)&(p0>=add)]=0
   dm=stats(y[dev],pr[dev])
   if dm['found']<base['found'] or dm['false']>base['false'] or dm['macro']<base['macro']:continue
   tm=stats(y[tst],pr[tst]);full=stats(y,pr)
   res.append(dict(candidate=name,veto=veto,add=add,dev_score=score(dm),**{'dev_'+k:v for k,v in dm.items()},**{'test_'+k:v for k,v in tm.items()},**{'all_'+k:v for k,v in full.items()}))
   preds[name,veto,add]=pr
r=pd.DataFrame(res).sort_values('dev_score',ascending=False);print(r.head(15).to_string(index=False))
sel=r.iloc[0];pr=preds[sel.candidate,sel.veto,sel['add']];print('selected',sel.to_dict());print('holdout',stats(y[tst],pr[tst]),'overall',stats(y,pr))
r.to_csv(args.work_dir/'v34_override_selection.csv',index=False)
a.assign(candidate_prediction=LABELS[pr]).to_csv(args.work_dir/'v34_override_selected.csv',index=False)
