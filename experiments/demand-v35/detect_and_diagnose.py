"""Reproduce the observed-window detection and the monthly uncertainty diagnostic."""
from pathlib import Path
import argparse,sys
sys.path.insert(0,str(Path.cwd()))
import numpy as np,pandas as pd
from ML.monthly_demand import pooled_features,detect_observed_declines,DEV,TEST
p=argparse.ArgumentParser(description=__doc__);p.add_argument("panel",type=Path);p.add_argument("--output-dir",type=Path,required=True)
a=p.parse_args();a.output_dir.mkdir(parents=True,exist_ok=True)
panel=pd.read_csv(a.panel)
detect_observed_declines(panel).to_csv(a.output_dir/"observed_detection.csv",index=False)
d=pooled_features(panel);out=[]
for tag,months in [("development",DEV),("holdout",TEST)]:
    rng=np.random.default_rng(42)
    for x in d.loc[d.eligible & d.next_month.isin(months)].itertuples():
        prior=rng.beta(x.skill_mentions+.5,x.descriptions-x.skill_mentions+.5,20000)
        current=rng.beta(x.next_mentions+.5,x.next_descriptions-x.next_mentions+.5,20000)
        out.append(dict(phase=tag,skill=x.skill,month=x.month,next_month=x.next_month,observed=x.observed,
                        posterior_probability_decrease_gt10=float((current<.9*prior).mean())))
pd.DataFrame(out).to_csv(a.output_dir/"label_uncertainty.csv",index=False)
