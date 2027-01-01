"""Rebuild v32+ from yearly aggregates and verify both public tables."""
import argparse
from io import StringIO

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import signals, ensemble, momentum, editors, retention, forecast_extension as extension
from .v32_features import known_rows

LABELS = ensemble.LABELS.tolist()
KEY = ['target_year','category','skill']
STATS = ['logshare','gap','loyalty','prev','long','delta','intentGrowth','sampleRisk',
         'weighted','annual','half','retain_delta','geo_weighted','hist_decline',
         'hist_plan_adjusted','hist_last_growth','hist_growth_sd','hist_n',
         'gap_rel','loyalty_rel','prev_rel','logshare_rel','intentGrowth_rel']


def compact(issued):
    if issued.duplicated(KEY).any() or {'observed','growth','adoption_next'} & set(issued):
        raise ValueError('Invalid issuance')
    if not issued[LABELS].sum(axis=1).eq(72).all():
        raise ValueError('Expected all v32 votes')
    cols = KEY+['status','decline_alert','predicted_growth']+LABELS
    out = issued[cols].rename(columns={'status':'v32'}).copy()
    out.decline_alert = out.decline_alert.eq(True)
    out.predicted_growth = out.predicted_growth.round(10)
    return out.sort_values(KEY).reset_index(drop=True)


def estimates(issued):
    year, = issued.target_year.unique()
    if {'observed','growth','adoption_next'} & set(issued) or issued.duplicated(KEY).any():
        raise ValueError('Targets cannot enter forecasts')
    panel = known_rows(int(year))
    train = panel[panel.target_year.between(2019,year-1) & panel.growth.notna()]
    current = panel[panel.target_year.eq(year)]
    if not current.growth.isna().all() or train.target_year.max() >= year:
        raise ValueError('Future data')
    keys = issued[KEY].merge(current[KEY+STATS], on=KEY, validate='1:1')
    if len(keys) != len(issued):
        raise ValueError('Incomplete v32 features')
    y = np.select([train.growth.lt(-.1),train.growth.gt(.1)],['DECLINING','RISING'],'STABLE')
    result = issued.copy()
    result['train_end'] = int(train.target_year.max())
    use = [k for k in STATS if train[k].notna().any()]
    for name,weight in [('natural',None),('balanced','balanced')]:
        models = [make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),
                                LogisticRegression(C=.03,max_iter=500,class_weight=weight)),
                  make_pipeline(SimpleImputer(strategy='median'),
                                ExtraTreesClassifier(n_estimators=300,min_samples_leaf=8,
                                                     class_weight=weight,random_state=32))]
        ps = []
        for m in models:
            m.fit(train[use],y)
            ps.append(pd.DataFrame(m.predict_proba(keys[use]),columns=m.classes_)[LABELS].to_numpy())
        result[[name+'_'+k for k in LABELS]] = np.mean(ps,axis=0).round(10)
    return result


def decide(d, balance, margin):
    """Preserve v32 when evidence is weak or its separate strict alarm fired."""
    if not 0 <= balance <= 1 or not 0 <= margin <= 1:
        raise ValueError('Invalid calibration')
    initial = pd.Categorical(d.v32,categories=LABELS).codes
    if (initial<0).any():
        raise ValueError('Unknown initial class')
    def cols(mode):
        return d[[mode+'_'+k for k in LABELS]].to_numpy()
    p = (1-balance)*cols('natural')+balance*cols('balanced')
    votes = d[LABELS].to_numpy()/72
    # Raw votes help distinguish a narrow lead from a unanimous decision.
    p = .8*p + .2*votes
    ix = np.arange(len(d))
    keep = p.max(axis=1) - p[ix,initial] <= margin
    return np.array(LABELS)[np.where(keep | d.decline_alert.to_numpy(),initial,p.argmax(axis=1))]


def adjust(d, stable_margin, direction_margin):
    # Reconsider a direction only if the population model strongly favors stability.
    stable = decide(d,0.,stable_margin)
    directional = decide(d,1.,direction_margin)
    return np.where((stable=='STABLE') & d.v32.ne('STABLE'),stable,
                    np.where((directional!='STABLE') & d.v32.eq('STABLE'),directional,d.v32))


def allowed(past, year):
    if past.target_year.ge(year).any() or past.duplicated(KEY).any():
        raise ValueError('Expected unique earlier outcomes only')
    years = {year-2,year-1}
    valid = past[past.target_year.isin(years)].dropna(subset=['observed'])
    if set(valid.target_year) != years:
        raise ValueError('Two completed waves required')
    result = []
    for name,g in valid.groupby('category'):
        if set(g.target_year)!=years:
            continue
        def helps(f):
            initial, revised = f.v32.eq(f.observed), f.status.eq(f.observed)
            return revised.sum()>initial.sum() and all(
                (revised & f.observed.eq(k)).sum()>=(initial & f.observed.eq(k)).sum()
                for k in LABELS)
        if all(helps(f) for _,f in g.groupby('target_year')):
            result.append(name)
    return sorted(result)


def apply(issued, past):
    year, = issued.target_year.unique()
    if 'observed' in issued or issued.duplicated(KEY).any() or not issued.train_end.lt(year).all():
        raise ValueError('Invalid issuance')
    eligible = allowed(past,year)
    result = issued.copy()
    result['unfiltered'] = issued.status
    result['eligible'] = issued.category.isin(eligible)
    result['status'] = issued.status.where(result.eligible & ~issued.decline_alert,issued.v32)
    return result


def release(issued, original):
    """Update just the final direction in a new copy of the complete v32 file."""
    keys = ['category','skill']
    base = pd.read_csv(StringIO(original),dtype=str,keep_default_na=False)
    if (len(issued)!=196 or not issued.target_year.eq(2027).all()
            or not issued.status.isin(LABELS).all() or issued.duplicated(keys).any()):
        raise ValueError('Unexpected 2027 population')
    before = base.set_index(keys)
    changes = issued.set_index(keys)
    if not before.loc[changes.index,'status'].equals(changes.v32):
        raise ValueError('Base forecast changed')
    if ((changes.v32!=changes.status) & (~changes.eligible | changes.decline_alert)).any():
        raise ValueError('Attempted to change protected status')
    before.loc[changes.index,'status'] = changes.status
    return before.reset_index()[base.columns]


def build():
    """Train chronologically. Score each year only after its decisions are final."""
    waves = pd.read_csv(ensemble.SOURCE / 'survey.csv')
    extra = pd.read_csv(extension.SOURCE)
    past = []
    for year in range(2024, 2028):
        primary = retention.predict(year)
        tools = extension.predict(year, extra)
        core = signals.assess(year, signals.confirm_history(year, primary, waves))
        editor_rows = extension.eligible(editors.confirm_editors(year, tools, extra))
        rows = pd.concat([momentum.site_population(core),
                          editor_rows[editor_rows.category == 'IDE']], ignore_index=True)
        issued = estimates(compact(rows))
        # Fixed margins selected on 2024–2025. These years only seed the guard.
        issued['status'] = adjust(issued, stable_margin=.4, direction_margin=1.)
        final = apply(issued, pd.concat(past, ignore_index=True)) if year >= 2026 else issued
        if year == 2027:
            providers = extension.predict(year, pd.read_csv(editors.PROVIDERS))
            numeric = editors.release(primary, tools, providers, extra)
            original = signals.release(primary, waves, numeric)
            return release(final, original).to_csv(index=False, lineterminator='\n'), history
        truth = editors.compare(year, core, tools, extra)
        scored = truth.drop(columns='status').merge(final[KEY+['status']], on=KEY, validate='1:1')
        if len(scored) != len(truth):
            raise ValueError('Missing historical predictions')
        past.append(issued.merge(truth[KEY+['observed']], on=KEY, validate='1:1'))
        if year == 2026:
            history = editors.retrospective(scored)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', required=True)
    parser.parse_args()
    from dashboard.services import forecast
    forecast.current()
    forecast.history()
    predicted, validation = build()
    for path, body in [(forecast.CURRENT, predicted), (forecast.HISTORY, validation)]:
        if path.read_text(encoding='utf-8-sig') != body:
            raise ValueError(f'Unexpected v32+ results in {path.name}')
        print(path.name, len(body.splitlines())-1, 'OK')
