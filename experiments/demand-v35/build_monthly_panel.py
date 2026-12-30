"""Aggregate public HH analyst archive offline. No vacancy-level records are exported."""
from __future__ import annotations
import argparse
import collections
import csv
import hashlib
import io
import math
from pathlib import Path
import re
import statistics
import sys
import zipfile

sys.path.insert(0,str(Path.cwd()))
from dashboard.services import profession as P

CHECKSUM="f06844d36e80147a11725aa8a434e74e48af618715255c6f38a06212a5cfdeea"
# Explicitly identified Russian cities; this is not coverage of all Russia.
CITIES={"Москва","Санкт-Петербург","Екатеринбург","Казань","Новосибирск","Краснодар",
        "Нижний Новгород","Самара","Воронеж","Ростов-на-Дону","Пермь","Владивосток",
        "Тюмень","Красноярск","Уфа","Челябинск","Саратов","Омск","Томск","Волгоград"}
ROLE_RE=re.compile(r'аналитик(?:\s+по)?\s+(?:данных|bi)|data\s+analyst|bi[-\s]+аналитик|business\s+intelligence|системн\w*\s+аналитик|system[s]?\s+analyst|продуктов\w*\s+аналитик|product\s+analyst',re.I)
ROLE_MAP={"Системный аналитик":"systems","BI-аналитик":"bi","Продуктовый аналитик":"product"}
MONTHS=[f"{y}-{m:02}" for y,m in [(2023,m) for m in range(8,13)]+[(2024,m) for m in range(1,8)]]
PERIODS=set(MONTHS)
STRATA=[(r,k) for r in ("moscow","petersburg","other_major") for k in ("systems","bi","product","other_it")]
FIELDS=("month","region","role","skill","vacancies","descriptions","skill_mentions","salary_mentions","median_salary")
def taxonomy():
    vocab,pattern,exact,_=P.read_vocabulary()
    with Path("ML/data/forecast_2027_v32.csv").open(encoding="utf-8-sig") as f:
        target={vocab.get(P.key(row["skill"]),row["skill"]) for row in csv.DictReader(f)}
    names={token:name for token,name in vocab.items()
           if name in target and len(token)>1 and token not in ("go","ai","c#","f#")}
    return target,names,P._compile([t for t in names if pattern.fullmatch(t)]),exact

def aggregate(path:Path, out:Path):
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=CHECKSUM:
            raise ValueError("Archive hash mismatch")
    skills,names,matcher,exact=taxonomy()
    totals=collections.Counter();den=collections.Counter();mentions=collections.Counter()
    salaries=collections.defaultdict(list);salary_counts=collections.Counter();seen=set()
    csv.field_size_limit(5_000_000)
    with zipfile.ZipFile(path) as z, io.TextIOWrapper(z.open("vacs.csv"),encoding="utf-8-sig",errors="replace") as f:
        for row in csv.reader(f,delimiter=";"):
            if len(row)<11 or not re.fullmatch(r"\d{5,12}",row[0]) or row[0] in seen or not re.fullmatch(r"\d\d\.\d\d\.20\d\d",row[1][:10]):
                continue
            month=row[1][6:10]+"-"+row[1][3:5]
            if month not in PERIODS or row[3] not in CITIES: continue
            role=ROLE_MAP.get(row[9])
            if not role:
                if row[9]!="Аналитик" or not ROLE_RE.search(row[2]):continue
                role="other_it"
            region={"Москва":"moscow","Санкт-Петербург":"petersburg"}.get(row[3],"other_major")
            seen.add(row[0]);bucket=(month,region,role)
            totals[bucket]+=1
            desc=P._plain(row[10]);title=P._plain(row[2])
            if not desc or len(desc)<=20:continue
            den[bucket]+=1
            try:salary=float(row[4].replace(",","."))
            except ValueError:salary=0.
            if not math.isfinite(salary) or salary<=0: salary=0.
            full=P._without_version(title+" "+desc) if hasattr(P,"_without_version") else title+" "+desc
            found=set()
            for match in matcher.finditer(full):
                token=P.key(match.group()); name=names.get(token)
                if name is None or (token in exact and (match.group()!=exact[token] or P._ambiguous(full,match))):continue
                found.add(name)
            for skill in found:
                key=(*bucket,skill);mentions[key]+=1
                if salary>0:salaries[key].append(salary)
    out.parent.mkdir(parents=True,exist_ok=True)
    # Pooled medians are recomputed from salaries in memory, never from cell medians.
    # No raw salary, ID, title or employer is exported.
    with out.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader()
        for month in MONTHS:
            for region,role in STRATA+[("all_major","all_it")]:
                buckets=[(month,r,k) for r,k in STRATA] if region=="all_major" else [(month,region,role)]
                n_total=sum(totals[b] for b in buckets);n_desc=sum(den[b] for b in buckets)
                for skill in sorted(skills):
                    hits=sum(mentions[(*b,skill)] for b in buckets)
                    amounts=[v for b in buckets for v in salaries[(*b,skill)]]
                    writer.writerow(dict(month=month,region=region,role=role,skill=skill,
                      vacancies=n_total,descriptions=n_desc,skill_mentions=hits,salary_mentions=len(amounts),
                      median_salary=round(statistics.median(amounts),2) if len(amounts)>=20 else ""))
    print("Selected unique vacancies by month:",{m:sum(totals[(m,r,k)] for r,k in STRATA) for m in MONTHS})
    print("Usable descriptions:",sum(den.values()), "selected IDs:",len(seen),"taxonomy:",len(skills))
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("archive",type=Path);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();aggregate(a.archive,a.output)
