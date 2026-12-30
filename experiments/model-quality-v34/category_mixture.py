# Domain-specific model selection within category, based only on past development years.
# Use the fixed raw classifier candidates from experiment grid and v32 fallback.
import argparse
from pathlib import Path
import pandas as pd,numpy as np,glob
parser=argparse.ArgumentParser();parser.add_argument("--work-dir",type=Path,required=True);args=parser.parse_args()
from scipy.special import expit
from sklearn.metrics import f1_score
L=np.array(['DECLINING','STABLE','RISING']);K=['target_year','category','skill']
d=pd.concat([pd.read_csv(x) for x in glob.glob(str(args.work_dir/'v34_quality_predictions*.csv'))]);sizes=d.groupby('candidate').size();d=d[d.candidate.isin(sizes[sizes.eq(437)].index)]
piv=d.pivot(index=K+['status','observed'],columns='candidate',values=['p0','p1','p2']);a=piv.index.to_frame(index=False)
y=pd.Categorical(a.observed,categories=L).codes;v=pd.Categorical(a.status,categories=L).codes;dev=a.target_year.lt(2026).values;tst=~dev
onehot=np.eye(3)[v];candidates={'v32':v}
for name,x in d.groupby('candidate'):
 mat=piv.loc[:,[('p0',name),('p1',name),('p2',name)]].to_numpy()
 if x.reg.iloc[0]:
  p=mat[:,0];lo=expit((np.log(.9)-p)/.1);hi=expit((p-np.log(1.1))/.1);mat=np.column_stack([lo,1-lo-hi,hi])
 for blend in (0,.3,.5):
  candidates[name+'_'+str(blend)]=((1-blend)*mat+blend*onehot).argmax(axis=1)
def s(y,p):
 m=f1_score(y,p,labels=[0,1,2],average='macro',zero_division=0);t=int(((y==0)&(p==0)).sum());fp=int(((y!=0)&(p==0)).sum());fn=int(((y==0)&(p!=0)).sum());pr=t/max(1,t+fp);re=t/max(1,t+fn)
 return m,pr,re,t,fp,.5*m+.25*min(pr,re)+.25*2*pr*re/max(1e-12,pr+re)
# Control overfit by shrinking category scores toward the whole development data.
global_scores={k:s(y[dev],p[dev])[-1] for k,p in candidates.items()};results=[]
for penal in (20,50,100):
 out=v.copy();sel=[]
 for cat in sorted(a.category.unique()):
  mask=a.category.eq(cat).values;tr=mask&dev
  if (y[tr]==0).sum()<3:choice='v32'
  else:
   n=tr.sum();ww=n/(n+penal)
   choice=max(candidates,key=lambda k:ww*s(y[tr],candidates[k][tr])[-1]+(1-ww)*global_scores[k])
  out[mask]=candidates[choice][mask];sel.append((cat,choice))
 results.append((s(y[dev],out[dev])[-1],penal,sel,out))
 print('penalty',penal,'dev',s(y[dev],out[dev]),'selection',sel)
score,p,sel,out=max(results,key=lambda z:z[0]);print('selected',p,sel,'test',s(y[tst],out[tst]),'all',s(y,out))
a.assign(candidate_prediction=L[out]).to_csv(args.work_dir/'v34_mixture_selected.csv',index=False)
