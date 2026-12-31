"""Reproducible, bounded ClickPy public read-only aggregate query.
Downloads are installation events, not developers, vacancies, or direct demand.
No raw log rows are downloaded. Local aggregate cache is excluded from Git.
"""
from pathlib import Path
import sys, json, hashlib, io, datetime
from urllib.request import urlopen
from urllib.parse import urlencode
import pandas as pd
import numpy as np
HERE=Path(__file__).resolve().parent
URL='https://sql-clickhouse.clickhouse.com'
BASKET=['pip','setuptools','wheel','requests','urllib3','numpy','pandas','scipy','six','python-dateutil','certifi','idna']

def fetch(cache):
    m=pd.read_csv(HERE/'packages.csv')
    packages=sorted(set(m.package)|set(BASKET))
    names=','.join("'"+p+"'" for p in packages)
    q=f"SELECT project,toStartOfMonth(date) AS month,sum(count) AS downloads,uniqExact(date) AS days FROM pypi.pypi_downloads_per_day WHERE project IN ({names}) AND date >= '2019-01-01' AND date < '2026-12-01' GROUP BY project,month ORDER BY project,month FORMAT CSVWithNames"
    if not cache.exists():
        with urlopen(URL+'?'+urlencode({'query':q,'user':'demo'}),timeout=90) as r: raw=r.read(3_000_000)
        cache.write_bytes(raw)
    raw=cache.read_bytes(); a=pd.read_csv(io.BytesIO(raw));a['month']=pd.to_datetime(a.month)
    assert not a.duplicated(['project','month']).any() and a.downloads.ge(0).all()
    assert set(a.project)<=set(packages) and a.days.le(a.month.dt.days_in_month).all()
    print(len(a),a.project.nunique(),a.month.min(),a.month.max(),flush=True)
    (HERE/'manifest.json').write_text(json.dumps({'source':URL,'query':q,'sha256':hashlib.sha256(raw).hexdigest(),'retrieved_utc':datetime.datetime.fromtimestamp(cache.stat().st_mtime,datetime.timezone.utc).isoformat(),'rows':len(a),'packages':a.project.nunique(),'basket':BASKET},indent=2))
    return a, m

def features(a,m):
    a=a[a.days.eq(a.month.dt.days_in_month)&a.downloads.gt(0)].copy()
    a['year']=a.month.dt.year;a['mon']=a.month.dt.month
    b=a[a.project.isin(BASKET)].groupby(['year','mon']).agg(basket=('downloads','sum'),n=('project','nunique')).reset_index()
    b=b[b.n.eq(len(BASKET))]
    a=a.merge(b,on=['year','mon'],validate='m:1');a['share']=a.downloads/a.basket
    rows=[]
    for r in m.itertuples():
        x=a[a.project.eq(r.package)].set_index(['year','mon']).sort_index()
        for year in range(2020,2027):
            prev=x[x.index.get_level_values(0)==year-1].droplevel(0)
            cur=x[x.index.get_level_values(0)==year].droplevel(0)
            months=list(range(1,12))
            if not set(months)<=set(prev.index) or not set(months)<=set(cur.index):continue
            v=cur.loc[months];p=prev.loc[months]
            if p.downloads.sum()<11000:continue
            rel=np.log(v.share/p.share)
            rows.append(dict(category=r.category,skill=r.skill,source_year=year,
                 pypi_rel=np.log(v.share.sum()/p.share.sum()),pypi_med=rel.median(),pypi_recent=rel.loc[7:11].median(),
                 pypi_accel=rel.loc[7:11].median()-rel.loc[1:6].median(),pypi_down=(rel<np.log(.9)).mean(),pypi_vol=rel.std(),
                 pypi_absolute=np.log(v.downloads.sum()/p.downloads.sum()),pypi_level=np.log(v.share.mean())))
    out=pd.DataFrame(rows);assert not out.duplicated(['category','skill','source_year']).any()
    return out
if __name__=='__main__':
    a,m=fetch(Path(sys.argv[1]));d=features(a,m);d.to_csv(sys.argv[2],index=False); print('features',len(d),'skills',d.skill.nunique())
