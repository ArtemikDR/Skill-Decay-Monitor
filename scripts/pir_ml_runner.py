"""Bounded public-data ML executor for PIR. Only aggregate experiment reports in logs."""
from __future__ import annotations
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from urllib.error import URLError

ROOT = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / ("pir-ml-" + (os.environ.get("PIR_JOB_ID", "local-test") if re.fullmatch(r"[A-Za-z0-9_-]{5,80}",os.environ.get("PIR_JOB_ID","local-test")) else "invalid-job"))
STATE = ROOT / "state.json"
RESULT = ROOT / "result.json"
MODEL = os.environ.get("PIR_MODEL", "v32+")
KIND = os.environ.get("PIR_KIND", "search")
DATASET = os.environ.get("PIR_DATASET", "new")
JOB = os.environ.get("PIR_JOB_ID", "local-test")
SOURCE = os.environ.get("PIR_SOURCE", "auto")
ADAPTER = Path(__file__).resolve().parent / "pir_telegram_backtest.py"
TELEGRAM_FILE = "https://huggingface.co/datasets/alekseevpavel04/ru-it-vacancies/resolve/c522c3654cdf9dbef49b8095bc5344447dc3234f/aggregates/telegram_weekly.parquet"
TELEGRAM_SHA = "c3477f9a42a4ea24d22a181fc5e097340960a7c4ffdbd091d6c8ff61f16a5612"
REPO = "https://github.com/ArtemikDR/Izlom"
PINS = {
    "v32":"f0a5186e69b12511661340ba5ab5c266a65ef0d0",
    "v32+":"31dde8e6f86ee87f582cd463766127c185e8601a",
    "v35":"e7b9098bc727705fac1c0ae49713a3b60b63e96d",
    "v37":"e7b9098bc727705fac1c0ae49713a3b60b63e96d",
    "v38":"e7b9098bc727705fac1c0ae49713a3b60b63e96d",
    "v40":"e7b9098bc727705fac1c0ae49713a3b60b63e96d",
}
ROOT.mkdir(exist_ok=True, parents=True)

def result(state, message, **data):
    payload=dict(id=JOB,model=MODEL,kind=KIND,dataset=DATASET,source=SOURCE,state=state,message=message,**data)
    RESULT.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf-8")
    print("PIR stage:",state,flush=True)

def req_json(url, gh=False):
    headers={"User-Agent":"Izlom-PIR-public-research/1.0","Accept":"application/json"}
    if gh and os.environ.get("GH_TOKEN"):
        headers["Authorization"]="Bearer "+os.environ["GH_TOKEN"]
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=22) as r:
        return json.loads(r.read(2_000_000))

# Each experiment has its own target and an explicit eligibility gate.
# A proxy, mirror, or schema-only candidate never qualifies as new labelled training data.
MODEL_NEEDS = {
    'v32': 'годовые сопоставимые опросы Stack Overflow: использовал / хочет использовать, размер выборки, следующая волна для метки',
    'v32+': 'как v32, плюс сопоставимая история, удержание и контекст; метка следующей волны',
    'v35': 'вакансии РФ (аналитики), дата публикации, технология/навык, роль, регион и зарплата; непрерывные кварталы',
    'v37': 'дневные загрузки npm, сопоставление пакетов с навыками, ежегодные метки Stack Overflow',
    'v38': 'число вопросов по тегу и периоду Stack Overflow, сопоставление навыков, ежегодные метки опроса',
    'v40': 'исторические уникальные технические вакансии Djinni, навыки, дата публикации, непрерывные кварталы',
}
SO_BASE = 'https://github.com/StackExchange/Survey/tree/main/packages/archive'
HF_BASE = 'https://huggingface.co/datasets/'
SO_ARCHIVE = 'https://api.github.com/repos/StackExchange/Survey/contents/packages/archive'
HF_LICENSES = {'mit','apache-2.0','cc-by-4.0','cc0-1.0','odbl','odc-by','bsd-3-clause','bsd-2-clause'}

def source(model, name, url, status, detail):
    return dict(name=f'{model}: {name}', url=url, status=status, detail=detail[:490])

def schema_names(info):
    cols=set()
    for config in (info.get('dataset_info') or {}).values():
        if not isinstance(config,dict):continue
        for col in (config.get('features') or {}):
            cols.add(re.sub(r'[^a-z0-9]','',col.lower()))
    return cols

def vacancy_columns(columns, model):
    groups=[{'id','vacancyid','jobid','postingid','advertisementid','url'},
            {'date','publisheddate','publishedat','createdat','postingdate','dateposted','published','publicationdate','datepublished','postedat'},
            {'skills','keyskills','technologies','technicalskills','skill','requirements','skillslist','tags'},
            {'title','jobtitle','vacancytitle','position','specialization','role','name'}]
    if model=='v35':
        groups += [{'region','city','location','area','country','regionname'}, {'salary','salaryfrom','salaryto','salarymin','salarymax','salaryrubfrom','salaryrubto','salaryrange','salaryrubmid'}]
    return all(columns & g for g in groups)

def official_survey():
    # The actual archive's published year directories, not README "updated" time.
    try:
        rows=req_json(SO_ARCHIVE, gh=True)
        years=sorted(int(x['name']) for x in rows if x.get('type')=='dir' and re.fullmatch(r'20\d\d',x.get('name','')))
        latest=max(years)
    except Exception:
        return (None, 'Не удалось проверить официальный архив. Не считаем данные найденными.')
    if latest<=2026:
        # 2016 predates the training archive. Check actual official schema, not card text.
        older='Более ранние волны требуют сверки анкет.'
        if 2016 in years:
            try:
                u='https://media.githubusercontent.com/media/StackExchange/Survey/main/packages/archive/2016/schema.csv'
                with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Izlom-PIR'}),timeout=12) as r:
                    schema=list(csv.reader(r.read(300000).decode('utf-8-sig').splitlines()))
                cols={row[0] for row in schema if row}
                if {'tech_do','tech_want'}<=cols:
                    older='2016: проверена схема tech_do/tech_want — кандидат расширения обучения, но формулировки и категории отличаются; нужен адаптер, не новый контроль.'
            except Exception:pass
        return (latest, f'Опубликованы волны до {latest}; 2017–2026 уже входят в исходный архив. {older} Новых независимых годовых меток нет.')
    try:
        files=req_json(SO_ARCHIVE+'/'+str(latest),gh=True)
        names={x.get('name') for x in files if isinstance(x,dict)}
        if not any(x in names for x in ('results.csv','survey_results_public.csv')) or not any(x in names for x in ('schema.csv','survey_results_schema.csv')):
            return (latest, f'Каталог {latest} появился, но CSV ответов или схема ещё не опубликованы.')
        return (latest, f'Найдены официальные файлы ответов и схемы {latest}; нужна проверка сопоставления вопросов, дат и адаптер до обучения. Не подставляем автоматически.')
    except Exception:
        return (latest, f'Каталог {latest} найден, содержимое не подтверждено.')

def npm_probe():
    from datetime import date,timedelta
    end=date.today().replace(day=1)-timedelta(days=1);start=end-timedelta(days=89)
    url=f'https://api.npmjs.org/downloads/range/{start}:{end}/react'
    try:
        data=req_json(url);rows=data.get('downloads',[])
        expected={(start+timedelta(days=i)).isoformat() for i in range(90)}
        days={x.get('day') for x in rows if type(x.get('downloads')) is int and x['downloads']>=0}
        if data.get('package')=='react' and days==expected and len(rows)==90:
            return source('v37','npm Downloads',url,'Признак найден, не метка', f'API подтвердил 90/90 дней React за {start}–{end}. Дальше нужен фиксированный словарь пакетов и годовые метки SO; загрузки не равны спросу на рынке труда.')
    except Exception:pass
    return source('v37','npm Downloads',url,'Проверка не пройдена','Не подтверждено непрерывное дневное покрытие; новые обучающие метки отсутствуют.')

def tags_probe():
    from datetime import date,datetime,timezone,timedelta
    end=date.today().replace(day=1);start=(end-timedelta(days=1)).replace(day=1)
    d=lambda day:int(datetime(day.year,day.month,day.day,tzinfo=timezone.utc).timestamp())
    url='https://api.stackexchange.com/2.3/questions?'+urllib.parse.urlencode({'site':'stackoverflow','tagged':'python','fromdate':d(start),'todate':d(end)-1,'filter':'total'})
    try:
        data=req_json(url);count=data.get('total')
        if type(count) is int and count>=0:
            return source('v38','Stack Exchange API','https://api.stackexchange.com/docs/questions','Признак найден, не метка',f'API подтвердил месячный агрегат python, {start:%Y-%m}: {count} вопросов. Для обучения нужны сопоставленные теги, знаменатель, исторические ряды и годовые метки SO.')
    except Exception:pass
    return source('v38','Stack Exchange API','https://api.stackexchange.com/docs/questions','Проверка не пройдена','Не подтверждён месячный агрегат; новые годовые метки отсутствуют.')

def telegram_probe():
    # Previously audited fixed aggregate, not new/unique postings nor exact HH source.
    url=HF_BASE+'alekseevpavel04/ru-it-vacancies'
    file=url+'/resolve/c522c3654cdf9dbef49b8095bc5344447dc3234f/aggregates/telegram_weekly.parquet'
    try:
        with urllib.request.urlopen(urllib.request.Request(file,headers={'User-Agent':'Izlom-PIR'}),timeout=12) as r:raw=r.read(180000)
        if hashlib.sha256(raw).hexdigest()=='c3477f9a42a4ea24d22a181fc5e097340960a7c4ffdbd091d6c8ff61f16a5612':
            return source('v35','Telegram РФ (архив)','https://huggingface.co/datasets/alekseevpavel04/ru-it-vacancies','Проверен, отдельный эксперимент','Хеш архива совпал. 494 недели 2017–2026 и 473 навыка; агрегаты постов, не уникальные вакансии HH. Уже использован 2 января. Для исходной v35 нужны новые вакансии аналитиков с датой, регионом и зарплатой.')
    except Exception:pass
    return source('v35','Telegram РФ (архив)',url,'Старый эксперимент, не перепроверен','Ранее применялся отдельный агрегат постов. Новая совместимая выборка HH не подтверждена.')

def djinni_probe():
    url=HF_BASE+'lang-uk/recruitment-dataset-job-descriptions-english'
    try:
        data=req_json('https://huggingface.co/api/datasets/lang-uk/recruitment-dataset-job-descriptions-english/revision/b56a6054c10f1266a141e37c8df66c79ff2863af')
        if data.get('sha')=='b56a6054c10f1266a141e37c8df66c79ff2863af' and any(x.get('rfilename')=='data/train-00000-of-00001.parquet' for x in data.get('siblings',[])):
            return source('v40','Djinni (архив)',url,'Проверенный старый архив','Зафиксированная версия существует; исходный benchmark: 141 897 уникальных объявлений, 2020–2023. Уже использован. Нужен новый непрерывный период или независимый рынок с отдельной оценкой.')
    except Exception:pass
    return source('v40','Djinni (архив)',url,'Новой выборки нет','Старый закреплённый архив уже в benchmark; обновление не подтверждено.')

def target_match(model,name,meta):
    card=meta.get('cardData') or {}
    fields=' '.join(str(v)[:3000] for v in (name,meta.get('description',''),card.get('pretty_name',''),card.get('language',''),card.get('tags',''))).lower()
    if model=='v35':
        if re.search(r'kazakh|казах|belarus|белару|ukrain|украин|uzbek|узбек|kyrgyz|кыргыз',fields):return False
        return bool(re.search(r'russia|russian federation|росси|ru-it-vacanc|hh[._-]ru|headhunter-russia',fields))
    return 'djinni' in fields

def vacancy_candidates(model):
    # Bounded discovery: require a reuse license and actual metadata schema.
    # No personal vacancy text is downloaded. Candidate is NOT admitted as training data.
    queries=['headhunter','hh vacancies','ru-it-vacancies'] if model=='v35' else ['djinni','IT job postings','historical job vacancies']
    checked=set()
    for query in queries:
        try:
            data=req_json('https://huggingface.co/api/datasets?'+urllib.parse.urlencode({'search':query,'limit':5}))
            for x in data if isinstance(data,list) else []:
                name=x.get('id','')
                if not re.fullmatch(r'[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+',name) or name in checked:continue
                checked.add(name)
                tags=x.get('tags',[]);lic=[t[8:] for t in tags if isinstance(t,str) and t.startswith('license:') and t[8:] in HF_LICENSES]
                if not lic or x.get('private') or x.get('gated'):continue
                try:
                    meta=req_json('https://huggingface.co/api/datasets/'+name)
                    if not target_match(model,name,meta):continue
                    info=req_json('https://datasets-server.huggingface.co/info?'+urllib.parse.urlencode({'dataset':name}))
                except Exception:continue
                if vacancy_columns(schema_names(info),model):
                    return source(model,name,HF_BASE+name,'Схема подходит; период не проверен',f'Есть требуемые колонки, лицензия {lic[0]}. Регион/рынок заявлен в карточке; нужны реальные даты, полнота кварталов, роль, дедупликация, контрольный период. Обучение пока запрещено.')
        except Exception:continue
    return None

def find_sources(model=None):
    from concurrent.futures import ThreadPoolExecutor
    selected=[model] if model in MODEL_NEEDS else list(MODEL_NEEDS)
    # Global search returns one explicit verdict per model, plus at most two schema candidates.
    out=[];extra=[]
    needs_survey=any(x in selected for x in ('v32','v32+','v37','v38'))
    with ThreadPoolExecutor(max_workers=6) as ex:
        survey=ex.submit(official_survey) if needs_survey else None
        jobs={m:ex.submit(f) for m,f in [('v35',telegram_probe),('v37',npm_probe),('v38',tags_probe),('v40',djinni_probe)] if m in selected}
        candidates={m:ex.submit(vacancy_candidates,m) for m in ('v35','v40') if m in selected}
        for m in selected:
            if m in ('v32','v32+'):
                latest,detail=survey.result()
                out.append(source(m,'Stack Overflow Developer Survey',SO_BASE,'Новых меток нет' if latest and latest<=2026 else 'Требуется проверка',detail+' Требования: '+MODEL_NEEDS[m]))
            else:
                out.append(jobs[m].result())
                if m in candidates:
                    candidate=candidates[m].result()
                    if candidate:extra.append(candidate)
    return out+extra

def run(args,cwd,timeout,label):
    # Training does not receive GitHub credentials and cannot deploy.
    env={k:v for k,v in os.environ.items() if not any(w in k.upper() for w in ("TOKEN","SECRET","PASSWORD","CREDENTIAL","AUTHORIZATION"))}
    env.update(PYTHONUNBUFFERED="1",OMP_NUM_THREADS="2",OPENBLAS_NUM_THREADS="2",MKL_NUM_THREADS="2")
    path=ROOT/(label+".log")
    with path.open("wb") as out:
        r=subprocess.run([str(x) for x in args],cwd=cwd,env=env,stdout=out,stderr=subprocess.STDOUT,timeout=timeout)
    if r.returncode:raise RuntimeError(f"{label}: exit={r.returncode}. Подробный исходный журнал не публикуется.")
    print("PIR step complete:",label,flush=True)

def download_pinned(url,dest,expected):
    req=urllib.request.Request(url,headers={"User-Agent":"Izlom-PIR-public-research/1.0"})
    h=hashlib.sha256();size=0
    with urllib.request.urlopen(req,timeout=35) as r,dest.open("wb") as f:
        while b:=r.read(1024*1024):
            size+=len(b)
            if size>250*1024*1024:raise RuntimeError("Архив превышает лимит 250 МБ")
            f.write(b);h.update(b)
    if h.hexdigest()!=expected:raise RuntimeError("SHA256 исходного архива не совпадает")

def prepare_telegram():
    work=ROOT/'telegram';work.mkdir(exist_ok=True)
    download_pinned(TELEGRAM_FILE,ROOT/'telegram.parquet',TELEGRAM_SHA)
    run([sys.executable,'-m','venv',ROOT/'venv'],ROOT,60,'venv')
    py=ROOT/'venv/bin/python'
    run([py,'-m','pip','install','--disable-pip-version-check','numpy==2.3.5','pandas==2.2.3','scikit-learn==1.8.0','pyarrow==25.0.1','catboost==1.2.10'],ROOT,480,'dependencies')
    STATE.write_text(json.dumps({'work':str(work),'python':str(py),'adapter':'telegram'}),encoding='utf-8')

def transform_source():
    # Manual only. Prepare aggregate files, never publish raw respondent/vacancy records.
    out=ROOT/'prepared.csv'
    if SOURCE=='telegram-v35' and MODEL=='v35':
        prepare_telegram();st=json.loads(STATE.read_text());py=st['python']
        code="import sys,pandas as pd; sys.path.insert(0,sys.argv[1]); from pir_telegram_backtest import build; x=build(pd.read_parquet(sys.argv[2])); x.to_csv(sys.argv[3],index=False); print(len(x))"
        run([py,'-c',code,ADAPTER.parent,ROOT/'telegram.parquet',out],ROOT,180,'transform-telegram-aggregates')
        (ROOT/'telegram.parquet').unlink(missing_ok=True)
        detail='Месячная панель Telegram: интервалы долей при подавленных малых счётчиках, признаки и наблюдаемые метки. Отдельный эксперимент v35, не HH.'
    elif SOURCE=='survey-2016' and MODEL in ('v32','v32+'):
        from collections import Counter
        raw=ROOT/'survey-2016.csv'
        download_pinned('https://media.githubusercontent.com/media/StackExchange/Survey/main/packages/archive/2016/results.csv',raw,'8d7d0682039a0d5f5a59794def3271648e8cc36f6a85ed9e65d34a3a3ecc5cff')
        used=Counter();wanted=Counter();loyal=Counter();n=0
        try:
            with raw.open(encoding='utf-8-sig',newline='') as f:
                reader=csv.DictReader(f)
                if not {'tech_do','tech_want'}<=set(reader.fieldnames or []):raise RuntimeError('Не совпала официальная схема 2016')
                for row in reader:
                    def split(v):return {x.strip() for x in (v or '').split(';') if x.strip() and x.strip().lower() not in ('na','n/a','null')}
                    a,b=split(row.get('tech_do')),split(row.get('tech_want'))
                    if not a or not b:continue
                    n+=1;used.update(a);wanted.update(b);loyal.update(a&b)
            if n<100 or len(used)<10:raise RuntimeError('Недостаточно сопоставимых ответов или другой разделитель')
            with out.open('w',encoding='utf-8',newline='') as f:
                w=csv.writer(f);w.writerow(['year','raw_skill','joint_respondents','used','wanted','both','usage_share','wanted_share','retention'])
                for k in sorted(used.keys()|wanted.keys()):w.writerow([2016,k,n,used[k],wanted[k],loyal[k],used[k]/n,wanted[k]/n,loyal[k]/used[k] if used[k] else ''])
        finally:raw.unlink(missing_ok=True)
        detail=f'Официальный опрос 2016 SHA256 проверен: {n} совместных ответов, агрегаты долей и пересечений. Сырые названия навыков; анкета и знаменатели отличаются, требуется сопоставление с 2017 перед обучением; это не независимый тест. ODbL/DbCL, Stack Overflow Developer Survey.'
    elif SOURCE=='npm-react' and MODEL=='v37':
        from datetime import date,timedelta
        end=date.today().replace(day=1)-timedelta(days=1);start=(end.replace(day=1)-timedelta(days=1)).replace(day=1)
        start=(start-timedelta(days=1)).replace(day=1)
        data=req_json(f'https://api.npmjs.org/downloads/range/{start}:{end}/react');rows=data.get('downloads') or []
        expect={(start+timedelta(days=i)).isoformat() for i in range((end-start).days+1)}
        if len(rows)!=len(expect) or {r.get('day') for r in rows if type(r.get('downloads')) is int and r['downloads']>=0}!=expect:raise RuntimeError('Неполное дневное покрытие npm')
        months={}
        for r in rows:months[r['day'][:7]]=months.get(r['day'][:7],0)+r['downloads']
        with out.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f);w.writerow(['month','package','downloads']);w.writerows((m,'react',n) for m,n in sorted(months.items()))
        detail='Дневные счётчики React сведены в месячные суммы. Один пакет; без новых годовых меток SO не обучаем.'
    elif SOURCE=='so-python' and MODEL=='v38':
        from datetime import date,datetime,timedelta,timezone
        end=date.today().replace(day=1);months=[]
        for _ in range(3):
            start=(end-timedelta(days=1)).replace(day=1)
            ts=lambda d:int(datetime(d.year,d.month,d.day,tzinfo=timezone.utc).timestamp())
            url='https://api.stackexchange.com/2.3/questions?'+urllib.parse.urlencode({'site':'stackoverflow','tagged':'python','fromdate':ts(start),'todate':ts(end)-1,'filter':'total'})
            data=req_json(url);count=data.get('total')
            if type(count) is not int or count<0:raise RuntimeError('Нет подтверждённого счётчика вопросов')
            months.append((start.strftime('%Y-%m'),'python',count));end=start
            if data.get('backoff'):raise RuntimeError('API запросил паузу; повторите позже')
        with out.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f);w.writerow(['month','tag','questions']);w.writerows(sorted(months))
        detail='Три месячных счётчика вопросов python. Один тег; без годовых меток и знаменателя не обучаем.'
    else:
        result('blocked','Для выбранного источника пока нет проверенного адаптера либо отсутствуют исходные метки. Исходные данные не изменены.',scope=MODEL_NEEDS[MODEL]);return
    with out.open(encoding='utf-8',newline='') as f:rn=sum(1 for _ in csv.reader(f))-1
    if rn<1:raise RuntimeError('Преобразование не создало ни одной строки')
    data=out.read_bytes();sha=hashlib.sha256(data).hexdigest()
    artifact_dir=Path(os.environ.get("RUNNER_TEMP","/tmp"))/"pir-prepared-artifact";artifact_dir.mkdir(exist_ok=True);(artifact_dir/"prepared.csv").write_bytes(data)
    provenance={"telegram-v35":"alekseevpavel04/ru-it-vacancies, CC BY 4.0, "+TELEGRAM_FILE,"survey-2016":"Stack Overflow Developer Survey 2016, ODbL 1.0 / DbCL 1.0; https://github.com/StackExchange/Survey/tree/main/packages/archive/2016","npm-react":"npm Downloads API, https://api.npmjs.org/downloads/","so-python":"Stack Exchange API, https://api.stackexchange.com/docs/questions"}[SOURCE]
    (artifact_dir/"README.txt").write_text(provenance+"\n"+detail+"\nSHA256: "+sha+"\n",encoding="utf-8")
    result('completed',f'Преобразовано {rn} агрегированных строк. {detail}',scope=MODEL_NEEDS[MODEL],dataset_info=f'{rn} строк; SHA256 {sha}. Артефакт prepared.csv в запуске Actions; обучение не выполнялось.')

def prepare():
    if not re.fullmatch(r"[a-zA-Z0-9_-]{5,80}",JOB) or MODEL not in PINS or KIND not in ("search","train","transform") or DATASET not in ("new","existing") or SOURCE not in ("auto","telegram-v35","djinni-v40","survey-2016","npm-react","so-python","candidate"):
        raise ValueError("Invalid job parameters")
    if KIND=="transform":
        transform_source();return
    if KIND=="train" and SOURCE=='telegram-v35':
        if MODEL!='v35':raise ValueError('Источник не относится к модели')
        prepare_telegram();return
    if KIND=="train" and SOURCE=='djinni-v40':
        if MODEL!='v40' or DATASET!='existing':raise ValueError('Это известный архив v40')
    elif KIND=="train" and SOURCE!='auto':
        result('blocked','Выбранный источник требует отдельного преобразования и независимых меток; автоматическая подстановка запрещена.',scope=MODEL_NEEDS[MODEL]);return
    if KIND=="search" or DATASET=="new":
        sources=find_sources(None if KIND=="search" else MODEL)
        if KIND=="search":
            result("completed", "Проверены требования всех 6 моделей. Для каждой ниже указано: найдено ли подходящее дополнение, старый архив или новые метки. Новых полностью проверенных наборов для автоматического обучения пока нет.",sources=sources,scope="6 моделей · проверка источников, схем и доступных агрегатов; ни один непроверенный набор не допущен")
        else:
            result("blocked",f"{MODEL}: новый совместимый набор с независимыми метками пока не подтверждён. Поиск выполнен специально для этой модели. Требования: {MODEL_NEEDS[MODEL]}.",sources=sources,scope="Новые данные: схема, лицензия, временная совместимость и независимая проверка")
        return
    if MODEL=="v35":
        result("blocked","Исходный архив HH не включён в репозиторий; для честного повторного обучения нужен оригинальный проверенный ZIP SHA256 f06844… и разрешение на использование.",scope="РФ, аналитики, 2023–2024",sources=[{"name":"Kaggle HH Data Analyst Vacancies","url":"https://www.kaggle.com/datasets/lludop/data-nalyst-vacancies-on-headhunter-for-2023-2024","status":"Архив отсутствует","detail":"Лицензия автора Apache 2.0; права на исходные вакансии требуют проверки."}])
        return
    work=ROOT/"repo";work.mkdir(exist_ok=True)
    run(["git","init","-q"],work,30,"git-init")
    run(["git","fetch","--depth","1",REPO+".git",PINS[MODEL]],work,180,"fetch-pinned-code")
    run(["git","checkout","--detach","FETCH_HEAD"],work,120,"checkout")
    run([sys.executable,"-m","venv",ROOT/"venv"],ROOT,60,"venv")
    py=ROOT/"venv/bin/python"
    if MODEL=="v40":
        run([py,"-m","pip","install","--disable-pip-version-check","numpy==2.3.5","pandas==2.2.3","scikit-learn==1.8.0","pyarrow==25.0.1"],work,360,"dependencies")
        man=json.loads((work/"experiments/model-vacancy-v40/source_manifest.json").read_text())
        if man.get("license")!="MIT":raise RuntimeError("Не подтверждена ожидаемая MIT лицензия")
        pinned=man["download_url"]
        if not pinned.startswith("https://huggingface.co/datasets/lang-uk/recruitment-dataset-job-descriptions-english/resolve/b56a6054c10f1266a141e37c8df66c79ff2863af/"):raise RuntimeError("Непроверенный URL")
        download_pinned(pinned,ROOT/"djinni.parquet",man["sha256"])
    else:
        run([py,"-m","pip","install","--disable-pip-version-check","-r","requirements-ml.txt"],work,420,"dependencies")
    STATE.write_text(json.dumps({"work":str(work),"python":str(py),"pin":PINS[MODEL]}),encoding="utf-8")

def from_counts(rows):
    names=["DECLINING","STABLE","RISING"]
    pred=[r["status"] for r in rows];actual=[r["observed"] for r in rows]
    metrics={}
    for k in names:
        tp=sum(y==k and p==k for y,p in zip(actual,pred))
        fp=sum(y!=k and p==k for y,p in zip(actual,pred))
        fn=sum(y==k and p!=k for y,p in zip(actual,pred))
        metrics[k]=(tp,fp,fn,2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0)
    tp,fp,fn,_=metrics["DECLINING"]
    return dict(n=len(rows),tp=tp,fp=fp,fn=fn,macro_f1=100*sum(v[3] for v in metrics.values())/3,accuracy=100*sum(y==p for y,p in zip(actual,pred))/len(rows))
def pack_metric(x):
    d=x["declining"]
    return dict(n=int(x["n"]),tp=int(d.get("tp",d.get("found"))),fp=int(d.get("fp",d.get("false"))),fn=int(d.get("fn",d.get("missed"))),macro_f1=100*float(x["macro_f1"]),accuracy=100*float(x["accuracy"]))

def train():
    if RESULT.exists():return
    if not STATE.exists():raise RuntimeError("Подготовка не завершена")
    st=json.loads(STATE.read_text());work=Path(st["work"]);py=st["python"]
    if st.get('adapter')=='telegram':
        try:
            run([py,ADAPTER,ROOT/'telegram.parquet',ROOT/'telegram-metrics.json','--catboost'],work,1080,'telegram-v35-proxy-backtest')
            x=json.loads((ROOT/'telegram-metrics.json').read_text());m=x['all'][x['selected']]['test'];metrics={k:m[k] for k in ('n','tp','fp','fn','macro_f1','accuracy')}
        finally:(ROOT/'telegram.parquet').unlink(missing_ok=True)
        result('completed',f'Повторён отдельный эксперимент Telegram: {x["selected"]}, {m["unresolved"]} неопределённых меток. Это не исходная модель HH и не новый независимый тест.',scope='Telegram РФ · доля постов · 2025–09.2026; ранее проверенный архив',metrics=metrics,dataset_info='Закреплённый агрегат 494 недели, 473 навыка; не вакансии HH. Артефакт модели для Render не создан.',sources=[telegram_probe()]);return
    if MODEL in ("v32","v32+"):
        mod="ML.forecast_v32_plus" if MODEL=="v32+" else "ML.forecast_v32"
        run([py,"-B","-m",mod,"--check"],work,1080,"reproduce-frozen-model")
        csvpath=work/"ML/data"/("validation_2026_v32_plus.csv" if MODEL=="v32+" else "validation_2026_v32.csv")
        with csvpath.open(encoding="utf-8-sig",newline="") as f:metrics=from_counts(list(csv.DictReader(f)))
        scope="Stack Overflow · 153 сопоставленных строки, 2026; известная ретроспектива"
        label="Воспроизведён замороженный архив, не независимый новый тест."
    elif MODEL=="v37":
        run([py,"experiments/model-ecosystem-v37/backtest.py"],work,1020,"npm-backtest")
        x=json.loads((work/"experiments/model-ecosystem-v37/metrics.json").read_text())
        metrics=pack_metric(x["results"]["rule"]["periods"]["test_2026"]["all"])
        scope="Stack Overflow · test 2026, вариант rule v37 из исходного development-selection"
        label="Повторно обучен v37 на историческом наборе. Оценка rule отдельно от ретроспективных alert-вариантов."
    elif MODEL=="v38":
        run([py,"experiments/model-community-v38/backtest.py"],work,1080,"tags-backtest")
        x=json.loads((work/"experiments/model-community-v38/metrics.json").read_text())
        metrics=pack_metric(x["metrics"]["overall"]["test_2026"]["forecast"])
        scope="Stack Overflow · test 2026, development-picked overall v38"
        label="Повторно обучен v38 на сохранённых агрегатах, без нового независимого контроля."
    elif MODEL=="v40":
        raw=ROOT/"djinni.parquet"
        try:
            run([py,"experiments/model-vacancy-v40/build_panel.py",raw],work,420,"aggregate-pinned-corpus")
            run([py,"experiments/model-vacancy-v40/backtest.py"],work,480,"quarterly-backtest")
        finally:raw.unlink(missing_ok=True)
        x=json.loads((work/"experiments/model-vacancy-v40/metrics.json").read_text())
        chosen=x["selected_on_2022"]
        # The pre-registered selected logistic is the reported v40 benchmark.
        metrics=pack_metric(x["metrics"]["time_logistic_2023"])
        scope="Djinni · 176 skill-quarter контроль 2023; выбранная по 2022 logistic"
        label="Повторный независимый архив вакансий (другая популяция и target)."
    else:raise RuntimeError("Модель не поддерживается")
    result("completed",label,scope=scope,metrics=metrics,artifact=REPO+"/tree/"+PINS[MODEL],dataset_info="Сохранённые исторические данные, повторное обучение.")

def main():
    phase=sys.argv[1]
    if phase=="report":
        if not RESULT.exists():result("failed","Исполнитель прерван до формирования метрик. Проверьте статус сборки.")
        # One bounded parseable public line; no private data or secrets.
        print("PIR_RESULT_JSON="+RESULT.read_text(encoding="utf-8"),flush=True)
        return
    try:
        if phase=="prepare":prepare()
        elif phase=="train":train()
        else:raise ValueError("Invalid phase")
    except (RuntimeError,ValueError,KeyError,subprocess.TimeoutExpired,URLError,OSError) as exc:
        # Keep output free of arbitrary exception bodies (URLs, local paths and raw input).
        if isinstance(exc,RuntimeError) and len(str(exc))<250:message=str(exc)
        else:message="Этап "+phase+" завершился ошибкой "+type(exc).__name__+". Метрики не подтверждены."
        result("failed",message)

if __name__=="__main__":
    main()
