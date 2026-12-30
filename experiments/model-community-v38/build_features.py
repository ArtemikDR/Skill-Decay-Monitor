"""Research-only community signal from a retrospective 2026-Q3 snapshot."""
from pathlib import Path
import sys,hashlib
import numpy as np,pandas as pd
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
# Explicit aliases for exact-name variants. Avoid mapping broad clusters to a technology.
ALIASES={
('Languages','Bash/Shell'):'bash',('Languages','Bash/Shell (all shells)'):'bash',
('Languages','Visual Basic (.Net)'):'vb.net',('Databases','Microsoft SQL Server'):'sql-server',
('Databases','SQL Server'):'sql-server',('Databases','Oracle'):'oracle-database',
('Databases','Cloud Firestore'):'google-cloud-firestore',('Databases','Google BigQuery'):'google-bigquery',
('Databases','BigQuery'):'google-bigquery',('Databases','Microsoft Access'):'ms-access',
('Web','React'):'reactjs',('Web','Vue'):'vue.js',('Web','AngularJS'):'angularjs',
('Web','Angular.js'):'angularjs',('Platforms','Amazon Web Services (AWS)'):'amazon-web-services',
('Platforms','Google Cloud Platform/App Engine'):'google-cloud-platform',
('Platforms','Google Cloud'):'google-cloud-platform',('Platforms','Microsoft Azure'):'azure',
('Platforms','Mac OS'):'macos',('Platforms','Windows Desktop'):'windows',
('Platforms','Windows Desktop or Server'):'windows',('Platforms','Linux Desktop'):'linux',
('Platforms','Docker / Docker Compose'):'docker',('Platforms','Maven (build tool)'):'maven',
('IDE','Visual Studio Code'):'vs-code',('IDE','IntelliJ IDEA'):'intellij-idea',
('IDE','Jupyter Notebook/JupyterLab'):'jupyter-notebook',('IDE','IPython/Jupyter'):'jupyter-notebook'}
EXPECTED=['2ac7980374dd944a6d3208d3d6ecdb14117a51bc3b199765ab4bc4e2ae0d471f','d6b006acc2d7b5ba94768c7b0fab0bf55e55dde616b31d67a58c6312d94cfb54']
def run(tagfile,sitefile):
    for p,h in zip([tagfile,sitefile],EXPECTED):
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h
    a=pd.read_csv(tagfile);site=pd.read_csv(sitefile)
    assert len(a)==62012 and len(site)==5231
    assert not a.duplicated(['tag','period']).any()
    site=site[site.site.eq('stackoverflow.com')][['period','questions','active_askers']].rename(columns={'questions':'all_q','active_askers':'all_a'})
    a=a.merge(site,on='period',validate='m:1')
    a['year']=pd.to_datetime(a.period).dt.year
    a['month']=pd.to_datetime(a.period).dt.month
    a=a[a.year.between(2015,2026)&a.month.le(8)&~a.partial_period].copy()
    a['qshare']=a.questions/a.all_q
    a['ashare']=a.active_askers/a.all_a
    a['answer_rate']=a.answered_24h/a.eligible_24h
    names=pd.concat([pd.read_csv(ROOT/'ML/data/v25/survey.csv'),pd.read_csv(ROOT/'ML/data/v30_extra.csv')],ignore_index=True)[['category','skill']].drop_duplicates()
    names=names[names.category.isin(['Languages','Databases','Web','Platforms','IDE'])].copy()
    names['tag']=[ALIASES.get((c,s),s.lower()) for c,s in zip(names.category,names.skill)]
    names=names[names.tag.isin(a.tag.unique())]
    names.to_csv(HERE/'tag_mapping.csv',index=False)
    # Keep only time-local activity counts and response-within-24h (not ever answered/closed).
    # All Jan–Aug periods end well before prediction cutoff Nov.
    readcols=['questions','active_askers','qshare','ashare','answer_rate']
    old=a[['tag','year','month']+readcols].copy();old.year+=1
    a=a.merge(old,on=['tag','year','month'],how='left',suffixes=('','_prior'),validate='1:1')
    rows=[]
    for (tag,year),g in a.groupby(['tag','year']):
        if len(g)!=8 or g.month.tolist()!=list(range(1,9)):g=g.sort_values('month')
        if len(g)!=8 or g.month.tolist()!=list(range(1,9)):continue
        if g.questions.sum()<80 or g.questions_prior.sum()<80 or g.questions_prior.isna().any():continue
        if (g[['qshare','qshare_prior','ashare','ashare_prior']]<=0).any().any():continue
        rel=np.log(g.qshare/g.qshare_prior).to_numpy()
        absolute=np.log(g.questions/g.questions_prior).to_numpy()
        asrel=np.log(g.ashare/g.ashare_prior).to_numpy()
        rows.append(dict(tag=tag,source_year=year,so_q_rel=np.median(rel),so_q_abs=np.median(absolute),
                         so_q_recent=np.median(rel[-3:]),so_q_accel=np.median(rel[-3:])-np.median(rel[:5]),
                         so_a_rel=np.median(asrel),so_answer_delta=(g.answer_rate-g.answer_rate_prior).median(),
                         so_q_level=np.log(g.questions.sum()/g.all_q.sum()),so_q_sd=np.std(rel)))
    f=pd.DataFrame(rows).merge(names,on='tag',validate='m:m')
    prior=f[['category','skill','source_year','so_q_rel']].rename(columns={'so_q_rel':'so_q_prev'});prior.source_year+=1
    f=f.merge(prior,on=['category','skill','source_year'],how='left',validate='1:1')
    f=f[f.source_year.ge(2017)].sort_values(['source_year','category','skill'])
    f.to_csv(HERE/'tag_features.csv',index=False)
    print('mapping',len(names),'unique tags',names.tag.nunique(),'features',len(f),f.groupby('source_year').size().to_dict())
if __name__=='__main__':run(*sys.argv[1:])
