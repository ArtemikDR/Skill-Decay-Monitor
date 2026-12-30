import argparse
from pathlib import Path
import pandas as pd,numpy as np,glob
parser=argparse.ArgumentParser();parser.add_argument("--work-dir",type=Path,required=True);args=parser.parse_args()
from sklearn.metrics import f1_score,accuracy_score
LABELS=np.array(['DECLINING','STABLE','RISING'])
K=['target_year','category','skill']
files=glob.glob(str(args.work_dir/'v34_quality_predictions*.csv'))
d=pd.concat([pd.read_csv(x) for x in files]); sizes=d.groupby('candidate').size();d=d[d.candidate.isin(sizes[sizes.eq(437)].index)]
piv=d.pivot(index=K+['status','observed'],columns='candidate',values=['p0','p1','p2'])
a=piv.index.to_frame(index=False);y=pd.Categorical(a.observed,categories=LABELS).codes;v=pd.Categorical(a.status,categories=LABELS).codes;dev=a.target_year.lt(2026).values;tst=~dev
onehot=np.eye(3)[v]
def metrics(y,p):
 out={}
 for i,label in enumerate(LABELS):
  tp=((y==i)&(p==i)).sum();fp=((y!=i)&(p==i)).sum();fn=((y==i)&(p!=i)).sum();pr=tp/max(1,tp+fp);re=tp/max(1,tp+fn)
  out[label]={'tp':int(tp),'fp':int(fp),'fn':int(fn),'p':float(pr),'r':float(re),'f1':float(2*pr*re/max(1e-12,pr+re))}
 out['macro']=float(np.mean([out[l]['f1'] for l in LABELS]));out['acc']=float((y==p).mean());return out
def score(m):
 # Both decline precision and recall matter. Penalize the weakest class.
 dec=m['DECLINING'];return .5*m['macro']+.25*dec['f1']+.25*min(dec['p'],dec['r'])
P={}
for name,rows in d.groupby('candidate'):
 mat=piv.loc[:,[('p0',name),('p1',name),('p2',name)]].to_numpy()
 if rows.reg.iloc[0]:
  p=mat[:,0]; lower=np.log(.90);upper=np.log(1.10)
  # Convert point forecasts into soft ordinal scores, with a fixed 0.10-log-unit width.
  from scipy.special import expit
  lo=expit((lower-p)/.1);hi=expit((p-upper)/.1);soft=np.column_stack([lo,1-lo-hi,hi]);P[name]=soft
 else:P[name]=mat
for filter_name,keys in [('all',list(P)),('classifier',[n for n in P if not any(x in n for x in ('ridge','huber'))]),('external',[n for n in P if n.startswith('external')]),('compact',[n for n in P if n.startswith('compact')])]:
 if keys:P['ensemble_'+filter_name]=np.mean([P[n] for n in keys],axis=0)
res=[]; preds={}
for name,mat in P.items():
 # Fixed blends and class costs, selected only using 2024-25 development labels.
 for blend in [0,.15,.3]:
  for costs in [(1,1,1),(1.2,1,1),(1,.85,1.15),(.85,1,1.15),(1.15,1,1.15)]:
   q=(1-blend)*mat+blend*onehot
   pr=(q*np.asarray(costs)).argmax(axis=1)
   dm=metrics(y[dev],pr[dev]);tm=metrics(y[tst],pr[tst]);allm=metrics(y,pr)
   res.append(dict(candidate=name,blend=blend,costs=str(costs),dev_score=score(dm),dev_macro=dm['macro'],dev_dec_precision=dm['DECLINING']['p'],dev_dec_recall=dm['DECLINING']['r'],test_macro=tm['macro'],test_dec_precision=tm['DECLINING']['p'],test_dec_recall=tm['DECLINING']['r'],all_macro=allm['macro'],all_dec_precision=allm['DECLINING']['p'],all_dec_recall=allm['DECLINING']['r']))
   preds[(name,blend,str(costs))]=pr
r=pd.DataFrame(res).sort_values('dev_score',ascending=False);print('baseline',metrics(y[dev],v[dev]),metrics(y[tst],v[tst]),metrics(y,v));print(r.head(12).to_string(index=False))
sel=r.iloc[0];pred=preds[sel.candidate,sel.blend,sel.costs]
print('selected',sel.to_dict());print('holdout',metrics(y[tst],pred[tst]));print('overall',metrics(y,pred))
r.to_csv(args.work_dir/'v34_quality_selection.csv',index=False)
a.assign(candidate_prediction=LABELS[pred]).to_csv(args.work_dir/'v34_quality_selected.csv',index=False)
