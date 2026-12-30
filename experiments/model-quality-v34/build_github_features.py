import argparse, hashlib, json, sys
from pathlib import Path
import pandas as pd, numpy as np
parser=argparse.ArgumentParser(description="Build historical GitHub features from the archived snapshots")
parser.add_argument("--root",type=Path,required=True,help="Directory with <7sha>/data/{developers,languages,topics}.csv")
parser.add_argument("--output",type=Path,required=True)
args=parser.parse_args()
root=args.root
repo=Path.cwd()
manifest=json.loads((Path(__file__).parent/"github_manifest.json").read_text())
for source_year, item in manifest.items():
 for file,meta in item["files"].items():
  p=root/item["commit"][:7]/"data"/file
  if hashlib.sha256(p.read_bytes()).hexdigest()!=meta["sha256"]:
   raise ValueError(f"Unexpected data for {source_year} {file}")
snapshots={2023:'df08f35',2024:'8f7b24a',2025:'9dd7cfe',2026:'8d31adc'}
# One stable, interpretable proxy per surveyed technology; no synonym counts added (overlapping pushers).
language_alias={'bash/shell (all shells)':'shell','html/css':'html','lisp':'common lisp','visual basic (.net)':'visual basic .net','vba':'visual basic 6.0'}
# VBA vs VB6 not equivalent: do not match
language_alias['vba']='vba'
topic_alias={'amazon web services (aws)':'aws','microsoft azure':'azure','digital ocean':'digitalocean',
 'docker / docker compose':'docker','google cloud':'google-cloud','oracle cloud infrastructure (oci)':'oracle-cloud',
 'ibm cloud or watson':'ibm-cloud','ibm cloud':'ibm-cloud',
 'amazon redshift':'amazon-redshift','bigquery':'bigquery','cloud firestore':'firestore','cockroachdb':'cockroachdb',
 'cosmos db':'azure-cosmos-db','couch db':'couchdb','databricks sql':'databricks-sql','dynamodb':'dynamodb',
 'eventstoredb':'eventstoredb','firebase realtime database':'firebase-realtime-database','ibm db2':'db2',
 'microsoft access':'microsoft-access','microsoft sql server':'sql-server','oracle':'oracle-database',
 'apache solr':'solr','linode, now akamai':'linode','hetzner cloud':'hetzner-cloud',
 'maven (build tool)':'maven','rubygems / bundler':'rubygems','fly.io':'flyio',
 'asp.net':'aspnet','asp.net core':'aspnet-core','node.js':'nodejs','next.js':'nextjs',
 'nuxt.js':'nuxtjs','ruby on rails':'ruby-on-rails','play framework':'playframework',
 'solid.js':'solidjs','vue':'vuejs','express':'expressjs','spring boot':'spring-boot','yii 2':'yii2'}
# Generic words or umbrella services with semantics too uncertain for topic proxies.
excluded={'colocation','managed hosting','render','make','apt','cargo','pip','uv','bun','helm','poetry','pacman','composer','pip','nix','railway','oracle','h2','presto','flow','zephyr'}
# exact mapped names where deliberate specific topic disambiguates generic term
excluded -= {'oracle'}
# preserve explicit alias or exact token canonicalized to a topic slug
def mapping(category,name):
 s=name.casefold()
 if category=='Languages':
  if s in {'flow','zephyr','vba','micropython','mojo'}:return ('language',None)
  return 'language',language_alias.get(s,s)
 if s in excluded:return 'topic',None
 return 'topic',topic_alias.get(s,s.replace(' ','-'))

def load(path,kind):
 d=pd.read_csv(path,keep_default_na=False)
 d=d[d.iso2_code.ne('EU')].copy()
 if kind=='developer':
  idx=['year','quarter','iso2_code']
  val='developers'
 else:
  d[kind]=d[kind].str.casefold()
  idx=[kind,'year','quarter','iso2_code'];val='num_pushers'
 if d.duplicated(idx).any():
  print('duplicate',kind,d[d.duplicated(idx,False)][idx].head().to_dict('records'),file=sys.stderr)
  raise ValueError('duplicate key')
 if (d[val]<=0).any():raise ValueError('nonpositive counts')
 return d.set_index(idx)[val].sort_index()
def pair(devbase,obs, cur, q):
 try:
  a=obs.xs((cur,q),level=('year','quarter')).rename('a')
  b=obs.xs((cur-1,q),level=('year','quarter')).rename('b')
  da=devbase.xs((cur,q),level=('year','quarter')).rename('da')
  db=devbase.xs((cur-1,q),level=('year','quarter')).rename('db')
 except KeyError:return None
 r=pd.concat([a,b,da,db],axis=1,join='inner').dropna()
 if len(r)==0:return None
 log=np.log((r.a/r.da)/(r.b/r.db))
 # Same observed economies in both periods, never impute suppressed countries.
 cur_rate=r.a.sum()/r.da.sum(); prev_rate=r.b.sum()/r.db.sum()
 return dict(n=len(r),median=log.median(),weighted=np.log(cur_rate/prev_rate),
             spread=log.std(ddof=0),fall=(log<0).mean(),
             current_rate=cur_rate,prior_rate=prev_rate,
             coverage=r.da.sum()/da.sum(),prior_coverage=r.db.sum()/db.sum(),
             pusher_log_growth=np.log(r.a.sum()/r.b.sum()))

survey=pd.read_csv(repo/'ML/data/v25/survey.csv')
base_cols=['source_year','category','skill']
allout=[]
for sy,s in snapshots.items():
 folder=root/s/'data'
 dev=load(folder/'developers.csv','developer')
 langs=load(folder/'languages.csv','language')
 topics=load(folder/'topics.csv','topic')
 maxq=dev.reset_index().loc[lambda x:x.year.eq(sy),'quarter'].max()
 print(sy,s,'latest Q',maxq,flush=True)
 for row in survey.loc[survey.source_year.eq(sy),base_cols].itertuples(index=False):
  k,tag=mapping(row.category,row.skill)
  rec=dict(zip(base_cols,row))
  rec['gh_latest_quarter']=maxq;rec['gh_proxy_kind']=k;rec['gh_proxy']=tag
  series=langs if k=='language' else topics
  if tag is None or tag not in series.index.get_level_values(0):
   allout.append(rec);continue
  obs=series.xs(tag,level=0)
  for label,yr,q in [('q1',sy,1),('q2',sy,2),('q3',sy,3),('latest',sy,maxq),('prev_latest',sy-1,maxq),('prev2_latest',sy-2,maxq)]:
   if (yr==sy and q>maxq):continue
   result=pair(dev,obs,yr,q)
   if result:
    rec.update({f'gh_{label}_{key}':val for key,val in result.items()})
  for label,q in [('latest',maxq)]:
   for key in ['median','weighted','pusher_log_growth']:
    a=rec.get(f'gh_{label}_{key}',np.nan); b=rec.get(f'gh_prev_{label}_{key}',np.nan)
    rec['gh_accel_'+key]=a-b
  allout.append(rec)
data=pd.DataFrame(allout)
# Match all historical survey keys (earlier years absent, explicit null).
out=survey[base_cols].merge(data,on=base_cols,how='left',validate='1:1')
assert not out.duplicated(base_cols).any()
num=[c for c in out if c.startswith('gh_') and c not in ['gh_proxy_kind','gh_proxy']]
assert np.isfinite(out[num].dropna(how='all').fillna(0)).all().all()
for c in ['q1','q2','q3','latest','prev_latest','prev2_latest']:
 name='gh_'+c+'_n'
 if name not in out: continue
 print(c,out.groupby(['source_year','category'])[name].count().loc[2023:].to_dict(),flush=True)
out.to_csv(args.output,index=False,float_format='%.10g')
