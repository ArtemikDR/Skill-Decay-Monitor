"""Aggregate the official MIT-licensed Djinni vacancy corpus; no listing text exported."""
from pathlib import Path
import collections, hashlib, json, sys, datetime
import pandas as pd
import pyarrow.parquet as pq
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1];sys.path.insert(0,str(ROOT))
from dashboard.services import profession as P
DATASET='https://huggingface.co/datasets/lang-uk/recruitment-dataset-job-descriptions-english'
REV='b56a6054c10f1266a141e37c8df66c79ff2863af'
CHECKSUM='71dddaf0d9660f34ddf946953b67f54f1e7d60e22dcf9a4b8139b6378b18aab9'
MONTHS=pd.period_range('2020-01','2023-08',freq='M').astype(str).tolist() # September may be incomplete
# Source categories are job categories (not skill groups or geography).
TECH=set('JavaScript|Java|DevOps|.NET|QA Automation|QA|Node.js|PHP|Python|C++|Android|iOS|Data Science|Ruby|Golang|Sysadmin|SQL|Data Engineer|Unity|Security|Data Analyst|Scala|Flutter|Salesforce|Rust|Block-chain|SAP|React'.split('|'))

def aggregate(path):
    with open(path,'rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==CHECKSUM
    vocab,pattern,exact,_=P.read_vocabulary();cc=pd.read_csv(ROOT/'ML/data/forecast_2027_v32.csv')
    mapping={vocab.get(P.key(r.skill),r.skill):r.category for r in cc.itertuples()}
    # Use existing vocabulary with conservative exclusions for ordinary English words.
    skip={'go','ai','r','c','make','render','spring','unity','access','notion','teams','word','excel','powerpoint','spark','swift','rust','dart','assembly','crystal','scratch','sentry','solid','elm','bun','carbon','zig','groovy','mojo','gleam','fish','ninja','flow','react','query','code','chef','puppet','salt','cobol','fortran'}
    # Some single names are technology-specific if their case spelling or unambiguous alias is supplied.
    allow_exact={'react':'React','rust':'Rust','dart':'Dart','swift':'Swift','unity':'Unity','spark':'Spark','scala':'Scala','groovy':'Groovy','cobol':'COBOL','fortran':'Fortran','c++':'C++','c#':'C#','f#':'F#'}
    names={t:n for t,n in vocab.items() if n in mapping and len(t)>1 and (t not in skip or t in allow_exact) and pattern.fullmatch(t)}
    matcher=P._compile(names); seen=set(); den=collections.Counter(); counts=collections.Counter(); all_month=collections.Counter(); categories=collections.Counter()
    for batch in pq.ParquetFile(path).iter_batches(batch_size=4000,columns=['id','Published','Primary Keyword','Position','Long Description']):
        for r in batch.to_pylist():
            id=r['id'];month=r['Published'][:7];cat=r['Primary Keyword']
            if id in seen:continue
            seen.add(id);all_month[month]+=1
            if month not in MONTHS or cat not in TECH:continue
            desc=r['Long Description'];title=r['Position']
            if not isinstance(desc,str) or len(desc.strip())<=20:continue
            den[month]+=1;categories[cat]+=1
            s=P._without_version(P._plain((title or '')+' '+desc));found=set()
            for match in matcher.finditer(s):
                t=P.key(match.group()); name=names[t];case=allow_exact.get(t,exact.get(t))
                if case and (match.group()!=case or P._ambiguous(s,match)):continue
                found.add(name)
            for name in found:counts[month,name]+=1
    rows=[dict(month=m,category=mapping[s],skill=s,vacancies=den[m],mentions=counts[m,s]) for m in MONTHS for s in sorted(set(names.values()))]
    panel=pd.DataFrame(rows);assert panel.mentions.le(panel.vacancies).all() and panel.vacancies.gt(0).all()
    return panel,dict(dataset=DATASET,revision=REV,sha256=CHECKSUM,license='MIT',article='https://aclanthology.org/2024.unlp-1.2/',raw_unique=len(seen),raw_by_month=dict(sorted(all_month.items())),retained_technical=sum(den.values()),covered_months=len(MONTHS),denominator=dict(sorted(den.items())),job_categories=dict(sorted(categories.items())),skill_count=panel.skill.nunique(),excluded_ambiguous=sorted(skip-set(allow_exact)),exact_case=allow_exact)
if __name__=='__main__':
    path=Path(sys.argv[1]);a,meta=aggregate(path);out=HERE/'monthly_panel.csv';a.to_csv(out,index=False)
    meta.update(aggregate_sha256=hashlib.sha256(out.read_bytes()).hexdigest(),aggregate_rows=len(a),download_url=DATASET+'/resolve/'+REV+'/data/train-00000-of-00001.parquet',retrieval_date=datetime.datetime.fromtimestamp(path.stat().st_mtime,datetime.timezone.utc).date().isoformat())
    (HERE/'source_manifest.json').write_text(json.dumps(meta,indent=2));print(json.dumps(meta,indent=2))
