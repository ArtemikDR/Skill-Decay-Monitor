"""Download public npm package counts. Never infer missing values as zero."""
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request,urlopen
from urllib.error import HTTPError, URLError
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib,json,time,sys
import pandas as pd

HERE=Path(__file__).resolve().parent

def request(year, packages, cache, interval=None):
    start,end=interval or (f'{year}-01-01',f'{year}-11-30')
    base=f'https://api.npmjs.org/downloads/range/{start}:{end}'
    url=base+('/'+','.join(quote(p,safe='@') for p in packages) if packages else '')
    key=hashlib.sha256(url.encode()).hexdigest()
    path=cache/(key+'.json')
    if path.exists(): raw=path.read_bytes()
    else:
        for attempt in range(2):
            try:
                time.sleep(.5)
                with urlopen(Request(url,headers={'User-Agent':'IzlomResearch/1.0'}),timeout=20) as response: raw=response.read()
                break
            except HTTPError as e:
                if e.code in (400,404):
                    raw=json.dumps({'error':str(e)}).encode();break
                if e.code==429:
                    time.sleep(max(10,int(e.headers.get('Retry-After','10'))))
                elif e.code>=500:time.sleep(2**attempt)
                else:raise
            except (TimeoutError, URLError):time.sleep(2**attempt)
        else: return [],dict(url=url,sha256=None,records=0,error="request timeout after retry")
        path.write_bytes(raw)
    data=json.loads(raw)
    records={p:data.get(p) for p in packages} if len(packages)>1 else {(packages or ['__registry__'])[0]:data}
    rows=[]
    for pkg,d in records.items():
        if not d or not isinstance(d,dict) or 'downloads' not in d: continue
        a=pd.DataFrame(d['downloads'])
        if not len(a):continue
        dates=pd.to_datetime(a.day)
        expected=pd.date_range(start,end)
        if dates.duplicated().any() or set(dates)!=set(expected):
            print('INCOMPLETE',year,pkg,len(dates),flush=True);continue
        if a.downloads.isna().any() or (a.downloads<0).any():continue
        a['month']=dates.dt.strftime('%Y-%m')
        for month,g in a.groupby('month'):
            rows.append({'package':pkg,'month':month,'downloads':int(g.downloads.sum()),'days':len(g)})
    return rows,dict(url=url,sha256=hashlib.sha256(raw).hexdigest(),records=len(rows))

def main():
    cache=Path(sys.argv[1]);cache.mkdir(parents=True,exist_ok=True)
    m=pd.read_csv(HERE/'packages.csv')
    unscoped=m.package[~m.package.str.startswith('@')].tolist()
    scoped=m.package[m.package.str.startswith('@')].tolist()
    jobs=[(year,packages) for year in list(range(2022,2027))+list(range(2017,2022)) for packages in [unscoped,[],*[[p] for p in scoped]]]
    rows=[]; manifest=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for r,meta in pool.map(lambda j:request(*j,cache),jobs):
            rows+=r;manifest.append(meta)
            print(meta['url'],meta['records'],flush=True)
    # Retry only failed request ranges, via smaller supported public calls.
    from urllib.parse import unquote
    for item in manifest.copy():
        if item['sha256'] is not None: continue
        rest=item['url'].split('/range/')[1].split('/',1)
        year=int(rest[0][:4]); pkgs=unquote(rest[1]).split(',') if len(rest)>1 else []
        chunks=[pkgs[i:i+8] for i in range(0,len(pkgs),8)] or [[]]
        work=[(year,c,cache,(f'{year}-01-01',f'{year}-06-30')) for c in chunks]+[(year,c,cache,(f'{year}-07-01',f'{year}-11-30')) for c in chunks]
        with ThreadPoolExecutor(max_workers=3) as pool:
            for r,meta in pool.map(lambda j:request(*j),work):
                rows+=r;manifest.append(meta)
                print('recovery',meta['url'],meta['records'],flush=True)
    a=pd.DataFrame(rows).sort_values(['package','month'])
    assert not a.duplicated(['package','month']).any()
    a.to_csv(HERE/'npm_monthly.csv',index=False)
    (HERE/'npm_manifest.json').write_text(json.dumps(manifest,indent=2))
    print('monthly rows',len(a),'packages',a.package.nunique(),flush=True)

if __name__=='__main__': main()
