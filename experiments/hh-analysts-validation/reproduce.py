import argparse,csv,re,zipfile,io,collections,statistics,sys,html,json,math
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path.cwd()))
parser=argparse.ArgumentParser(description="Exploratory comparison of HH analyst vacancy archive; use from repository root.")
parser.add_argument("archive",type=Path)
parser.add_argument("--output",type=Path,default=Path("hh-analysts-aggregate.json"))
args=parser.parse_args()
with args.archive.open("rb") as f:
 if sha256(f.read()).hexdigest()!="f06844d36e80147a11725aa8a434e74e48af618715255c6f38a06212a5cfdeea":raise ValueError("Unexpected archive checksum")
from dashboard.services import profession as P
csv.field_size_limit(5_000_000)
target=set()
vocab,pattern,exact,_=P.read_vocabulary()
with open('ML/data/forecast_2027_v32.csv') as f:
 for r in csv.DictReader(f):
  target.add(vocab.get(P.key(r['skill']),r['skill']))
names={}
# Match only catalog aliases, exclude ambiguous single-letter names and bare Go to improve precision
for token,name in vocab.items():
 if name in target and len(token)>1 and token not in ('go','ai','c#','f#'):
  names[token]=name
# Preserve existing prose matcher vocabulary (tag-only tokens will not match as text).
pat=P._compile([t for t in names if pattern.fullmatch(t)])
role_re=re.compile(r'аналитик(?:\s+по)?\s+(?:данных|bi)|data\s+analyst|bi[-\s]+аналитик|business\s+intelligence|системн\w*\s+аналитик|system[s]?\s+analyst|продуктов\w*\s+аналитик|product\s+analyst',re.I)
records={}
roles=collections.Counter()
for row in csv.reader(io.TextIOWrapper(zipfile.ZipFile(args.archive).open('vacs.csv'),encoding='utf-8-sig',errors='replace'),delimiter=';'):
 if len(row)<11 or not re.fullmatch(r'\d{5,12}',row[0]) or row[0] in records or not re.fullmatch(r'\d\d\.\d\d\.20\d\d',row[1][:10]):continue
 dt=row[1][6:10]+'-'+row[1][3:5]
 p=0 if '2023-08'<=dt<='2024-01' else 1 if '2024-02'<=dt<='2024-07' else None
 if p is None:continue
 role=row[9]
 if role not in ('Системный аналитик','BI-аналитик','Продуктовый аналитик') and not (role=='Аналитик' and role_re.search(row[2])):continue
 desc=P._plain(row[10]); title=P._plain(row[2])
 try: salary=float(row[4].replace(',','.'))
 except ValueError: salary=0
 valid=bool(desc and len(desc)>20)
 records[row[0]]=(p,salary,valid,role)
 if not valid: continue
 roles[p,role]+=1
 full=P._without_version(title+' '+desc) if hasattr(P,'_without_version') else title+' '+desc
 found=set()
 for m in pat.finditer(full):
  t=P.key(m.group()); name=names.get(t)
  if name is None or (t in exact and (m.group()!=exact[t] or P._ambiguous(full,m))):continue
  found.add(name)
 records[row[0]]+=(found,)
C=[collections.Counter(),collections.Counter()]; S=[collections.defaultdict(list),collections.defaultdict(list)]; den=[0,0]; total=[0,0]; pos=[0,0]
for p,sal,valid,role,*rest in records.values():
 total[p]+=1
 if not valid:continue
 den[p]+=1;pos[p]+=sal>0
 for k in rest[0]:
  C[p][k]+=1
  if sal>0:S[p][k].append(sal)
print('total',total,'desc',den,'salary',pos,'roles',roles)
out=[]
for k,a in C[0].items():
 b=C[1][k]
 if min(a,b)<30:continue
 x,y=a/den[0],b/den[1];pool=(a+b)/sum(den)
 z=(y-x)/math.sqrt(pool*(1-pool)*(1/den[0]+1/den[1]))
 p=math.erfc(abs(z)/math.sqrt(2))
 sal0,sal1=S[0][k],S[1][k]
 out.append(dict(skill=k,n1=a,n2=b,share1=100*x,share2=100*y,change=100*(y/x-1),p=p,sn1=len(sal0),sn2=len(sal1),median1=statistics.median(sal0) if len(sal0)>=30 else None,median2=statistics.median(sal1) if len(sal1)>=30 else None))
out.sort(key=lambda a:a['p'])
for i,r in enumerate(out):r['bh']=r['p']*len(out)/(i+1)
q=1
for r in reversed(out):q=min(q,r['bh']);r['bh']=q
print('skills',len(out))
for row in sorted(out,key=lambda a:a['change']):print(row)
args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
