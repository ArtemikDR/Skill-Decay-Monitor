"""Experimental monthly vacancy-share panel and time-safe backtest.

Distinct from the yearly Stack Overflow target. Only aggregated counts are
required. 2023–24 analyst archive is a pilot, not a released Russian forecast.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

KEY=["month","skill"]
DEV=["2024-01","2024-02","2024-03"]
TEST=["2024-04","2024-05","2024-06","2024-07"]
LABELS=np.array(["DECLINING","STABLE","RISING"])

def pooled_features(panel:pd.DataFrame)->pd.DataFrame:
    """Fixed August composition, computed using only the first source month."""
    if panel.duplicated(["month","region","role","skill"]).any():
        raise ValueError("Duplicate monthly aggregate")
    if (panel.skill_mentions.lt(0)|panel.descriptions.lt(panel.skill_mentions)|
        panel.vacancies.lt(panel.descriptions)|panel.salary_mentions.gt(panel.skill_mentions)).any():
        raise ValueError("Invalid denominators")
    strata=panel.loc[panel.region.ne("all_major")].copy()
    pooled=panel.loc[panel.region.eq("all_major")].copy()
    # Denominators must be identical across skills within any given cohort.
    for col in ["descriptions","vacancies"]:
        if strata.groupby(["month","region","role"])[col].nunique().gt(1).any():
            raise ValueError("Inconsistent cohort denominators")
    first=strata.month.min()
    fixed=(strata.loc[strata.month.eq(first)].groupby(["region","role"]).descriptions.first())
    if fixed.sum()<=0:raise ValueError("Missing initial cohort")
    weights=(fixed/fixed.sum()).rename("weight")
    strata=strata.merge(weights,on=["region","role"],how="left",validate="many_to_one")
    strata["rate"]=strata.skill_mentions.div(strata.descriptions.where(strata.descriptions.gt(0)))
    strata["weighted"]=strata.rate*strata.weight
    # Keep rows missing when any positive-weight stratum is not observed; don't impute zero.
    strata["invalid_weight"]=strata.weight.where(strata.rate.isna(),0)
    standardized=strata.groupby(KEY).agg(adjusted_share=("weighted","sum"),
                                         observed_weight_missing=("invalid_weight","sum")).reset_index()
    standardized.loc[standardized.observed_weight_missing.gt(1e-12),"adjusted_share"]=np.nan
    data=pooled.merge(standardized,on=KEY,validate="1:1").sort_values(["skill","month"]).reset_index(drop=True)
    data["share"]=data.skill_mentions/data.descriptions.where(data.descriptions.gt(0))
    data["smooth_share"]=(data.skill_mentions+.5)/(data.descriptions+1)
    data["log_share"]=np.log(data.smooth_share)
    data["log_adj"]=np.log(data.adjusted_share.clip(lower=1e-6))
    data["log_mentions"]=np.log1p(data.skill_mentions)
    data["log_descriptions"]=np.log(data.descriptions.where(data.descriptions.gt(0)))
    data["salary_coverage"]=data.salary_mentions/data.skill_mentions.where(data.skill_mentions.gt(0))
    data["log_salary"]=np.log(data.median_salary.where(data.median_salary.gt(0)))
    g=data.groupby("skill",sort=False)
    for lag in (1,2,3):
        data[f"lag{lag}"]=g.log_share.shift(lag)
        data[f"growth{lag}"]=data.log_share-data[f"lag{lag}"]
        data[f"salary_growth{lag}"]=data.log_salary-g.log_salary.shift(lag)
    data["adj_growth1"]=data.log_adj-g.log_adj.shift()
    data["count_growth1"]=data.log_mentions-g.log_mentions.shift()
    data["market_growth1"]=data.log_descriptions-g.log_descriptions.shift()
    data["prior3"]=g.log_share.transform(lambda a:a.shift(1).rolling(3,min_periods=2).mean())
    data["reversion"]=data.log_share-data.prior3
    data["volatility"]=g.log_share.transform(lambda a:a.shift(1).rolling(3,min_periods=2).std())
    data["standard_error"]=np.sqrt((1-data.smooth_share)/(data.descriptions*data.smooth_share))
    data["momentum_accel"]=2*data.growth1-data.growth2
    data["cohort_gap"]=data.log_adj-data.log_share
    data["next_month"]=g.month.shift(-1)
    data["next_share"]=g.share.shift(-1)
    data["next_adjusted_share"]=g.adjusted_share.shift(-1)
    data["next_mentions"]=g.skill_mentions.shift(-1)
    data["next_descriptions"]=g.descriptions.shift(-1)
    # Forecast eligibility only depends on the issue month; a zero next count is a real observation.
    data["eligible"]=data.skill_mentions.ge(20)&data.descriptions.ge(500)&data.growth2.notna()
    data["growth"]=data.next_share/data.share.where(data.share.gt(0))-1
    data["adjusted_growth"]=data.next_adjusted_share/data.adjusted_share.where(data.adjusted_share.gt(0))-1
    for target,label in [("growth","observed"),("adjusted_growth","observed_adjusted")]:
        data[label]=np.select([data[target].lt(-.1),data[target].gt(.1)],["DECLINING","RISING"],default="STABLE")
        data.loc[data[target].isna(),label]=None
    return data.replace([np.inf,-np.inf],np.nan)

FEATURES=["log_share","log_mentions","log_descriptions","growth1","growth2","growth3",
          "reversion","volatility","standard_error","momentum_accel","count_growth1",
          "market_growth1","log_salary","salary_coverage","salary_growth1","salary_growth2",
          "log_adj","adj_growth1","cohort_gap"]
DEMAND_ONLY=FEATURES[:12]

def as_class(growth):
    return np.select([growth<-.1,growth>.1],["DECLINING","RISING"],default="STABLE")

def scores(actual,prediction):
    from sklearn.metrics import f1_score
    a,p=np.asarray(actual),np.asarray(prediction)
    if len(a)!=len(p) or not np.isin(a,LABELS).all() or not np.isin(p,LABELS).all():
        raise ValueError("Invalid completed prediction rows")
    result={"n":len(a),"macro_f1":float(f1_score(a,p,labels=LABELS,average="macro",zero_division=0)),
            "accuracy":float(np.mean(a==p))}
    for label in LABELS:
        tp=int(((a==label)&(p==label)).sum());fp=int(((a!=label)&(p==label)).sum())
        fn=int(((a==label)&(p!=label)).sum())
        result[label]={"found":tp,"false":fp,"missed":fn,"precision":tp/max(1,tp+fp),"recall":tp/max(1,tp+fn)}
    return result

def train_window(data:pd.DataFrame,target_month:str,truth_col:str="observed"):
    """Target outcomes for the test month are not allowed in model fitting."""
    eligible=data.eligible & data[truth_col].notna()
    train=data.loc[eligible&data.next_month.lt(target_month)].copy()
    # Forecast population selected using the issue month, not next month's counts.
    test=data.loc[eligible&data.next_month.eq(target_month)].copy()
    if not train.empty and train.next_month.max()>=target_month:raise ValueError("Future label")
    return train,test

def detect_observed_declines(panel:pd.DataFrame, *, months_per_window:int=3,
                             min_previous_mentions:int=30, fdr:float=.05)->pd.DataFrame:
    """Retrospective detection, never a forecast. Compare adjacent complete windows.

    Approximate one-sided test of rate ratio <0.9, with half-count correction
    for rare/zero counts. BH adjustment within each detection date. The result
    is an exploratory signal assuming independent vacancy IDs, not proof of
    causality. Repeated overlapping windows are not independent.
    """
    from scipy.special import ndtr
    pooled=panel.loc[panel.region.eq("all_major")].copy()
    months=sorted(pooled.month.unique());out=[]
    for i in range(2*months_per_window-1,len(months)):
        prior=months[i-2*months_per_window+1:i-months_per_window+1]
        current=months[i-months_per_window+1:i+1]
        groups=[]
        for window in (prior,current):
            part=pooled.loc[pooled.month.isin(window)]
            if part.groupby("skill").month.nunique().ne(months_per_window).any():
                raise ValueError("Incomplete comparison window")
            groups.append(part.groupby("skill")[["skill_mentions","descriptions","vacancies","salary_mentions"]].sum())
        a,b=groups
        d=a.merge(b,left_index=True,right_index=True,suffixes=("_prior","_current"),validate="1:1").reset_index()
        d=d.loc[d.skill_mentions_prior.ge(min_previous_mentions)&
                d.descriptions_prior.ge(1500)&d.descriptions_current.ge(1500)].copy()
        if d.empty:continue
        d["detected_month"]=months[i]
        d["prior_start"]=prior[0];d["prior_end"]=prior[-1];d["current_start"]=current[0]
        d["share_prior"]=d.skill_mentions_prior/d.descriptions_prior
        d["share_current"]=d.skill_mentions_current/d.descriptions_current
        d["relative_change"]=d.share_current/d.share_prior-1
        logratio=np.log(((d.skill_mentions_current+.5)/(d.descriptions_current+1))/
                        ((d.skill_mentions_prior+.5)/(d.descriptions_prior+1)))
        se=np.sqrt(1/(d.skill_mentions_prior+.5)-1/(d.descriptions_prior+1)+
                   1/(d.skill_mentions_current+.5)-1/(d.descriptions_current+1))
        d["p_decline"]=ndtr((logratio-np.log(.9))/se)
        d=d.sort_values("p_decline").reset_index(drop=True)
        q=d.p_decline.to_numpy()*len(d)/np.arange(1,len(d)+1)
        d["q_decline"]=np.minimum.accumulate(q[::-1])[::-1].clip(0,1)
        d["observed_decline_signal"]=d.relative_change.lt(-.1)&d.q_decline.le(fdr)
        out.append(d)
    return pd.concat(out,ignore_index=True) if out else pd.DataFrame()
