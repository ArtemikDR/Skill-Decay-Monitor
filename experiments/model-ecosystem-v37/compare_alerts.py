"""Exploratory source combination; not a selected release policy."""
from pathlib import Path
import json
import pandas as pd
HERE=Path(__file__).resolve().parent
a=pd.read_csv(HERE/'selected_predictions.csv')
d=a[a.candidate=='rule_npm_rel'].copy()
assert len(d)==437
baseline=d.status.eq('DECLINING')
npm=d.new_prediction.eq('DECLINING')
d['v32']=baseline
d['union']=baseline|npm
d['intersection']=baseline&(~d.covered|npm)
def metric(g,p):
    y=g.observed.eq('DECLINING')
    tp=int((y&p).sum());fp=int((~y&p).sum());fn=int((y&~p).sum())
    return dict(n=len(g),found=tp,false=fp,missed=fn,precision=tp/max(1,tp+fp),recall=tp/max(1,tp+fn))
groups={'development':d[d.target_year<2026],'test_2026':d[d.target_year==2026],'all':d,
        'covered_2026':d[d.covered&d.target_year.eq(2026)]}
res={k:{n:metric(g,g[n]) for n in ['v32','union','intersection']} for k,g in groups.items()}
(HERE/'exploratory_alerts.json').write_text(json.dumps(res,indent=2))
print(d.loc[d.target_year.eq(2026)&npm&~baseline,['skill','status','observed']].to_string(index=False))
