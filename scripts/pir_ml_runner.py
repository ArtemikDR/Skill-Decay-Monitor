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
THRESHOLD_RAW = os.environ.get("PIR_THRESHOLD", "0")
THRESHOLD = int(THRESHOLD_RAW) if re.fullmatch(r"(?:[0-9]|[1-9][0-9]|100)", THRESHOLD_RAW) else None
THRESHOLD_SUPPORTED = KIND=="train" and MODEL=="v35" and SOURCE=="telegram-v35"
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
    payload=dict(id=JOB,model=MODEL,kind=KIND,dataset=DATASET,source=SOURCE,threshold=THRESHOLD if THRESHOLD_SUPPORTED else None,state=state,message=message,**data)
    RESULT.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf-8")
    print("PIR stage:",state,flush=True)

def req_json(url, gh=False):
    headers={"User-Agent":"Izlom-PIR-public-research/1.0","Accept":"application/json"}
    if gh and urllib.parse.urlsplit(url).hostname=='api.github.com' and os.environ.get("GH_TOKEN"):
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
HF_LICENSES = {'mit','apache-2.0','cc-by-4.0','cc0-1.0','odbl','odc-by','bsd-3-clause','bsd-2-clause','cc-by-sa-4.0'}

def source(model, name, url, status, detail, key=None):
    if key is None:
        key={'Telegram РФ (архив)':'telegram-v35','Djinni (архив)':'djinni-v40',
             'npm Downloads':'npm-react','Stack Exchange API':'so-python',
             'Stack Overflow Developer Survey':'survey-2016'}.get(name,'candidate')
    return dict(name=f'{model}: {name}', model=model, key=key, source_key=key,
                url=url, status=status, detail=detail[:490])

def schema_names(info):
    """Check each actual dataset configuration independently (no union of incompatible tables)."""
    cfg=info.get('dataset_info') or {}
    if isinstance(cfg,dict) and 'features' in cfg:cfg={'default':cfg}
    configs=[]
    for config in cfg.values() if isinstance(cfg,dict) else []:
        if not isinstance(config,dict):continue
        feats=config.get('features') or {}
        if isinstance(feats,list):feats=[v.get('name','') for v in feats if isinstance(v,dict)]
        elif isinstance(feats,dict):feats=list(feats.keys())
        else:continue
        cols={re.sub(r'[^a-z0-9]','',str(col).lower()) for col in feats}
        if cols:configs.append(cols)
    return configs

def vacancy_columns(columns, model):
    groups=[{'id','vacancyid','jobid','postingid','advertisementid','url'},
            {'date','publisheddate','publishedat','createdat','postingdate','dateposted','published','publicationdate','datepublished','postedat'},
            {'skills','keyskills','technologies','technicalskills','skill','requirements','skillslist','tags','description','longdescription','cleandescription'},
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
        # Official archive metadata may hit unauthenticated GitHub's rate limit.
        # Check the documented public 2026 report independently; never infer that
        # a later wave is absent merely because the catalog cannot be read.
        try:
            url='https://survey.stackoverflow.co/2026/'
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Izlom-PIR-public-research/1.0'}),timeout=15) as r:
                body=r.read(800000).decode('utf-8',errors='replace')
            if '2026' in body and ('Stack Overflow' in body or 'stackoverflow' in body):
                return (None,'Официальная страница SO 2026 доступна, но каталог архивных CSV не подтверждён. Новые годовые метки не установлены; не подставляем автоматически.')
        except Exception:pass
        return (None,'Не удалось проверить официальный архив. Не считаем данные найденными.')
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
        return bool(re.search(r'russia|russian federation|росси|ru-it-vacanc|hh[._-]ru|hh[._-]vacanc|headhunter-russia',fields))
    return 'djinni' in fields

def vacancy_candidates(model):
    """Bounded public HF catalog search. Never train from a card or unioned schema."""
    queries=['headhunter','hh_vacancy','russian-it-vacancy','ru-it-vacancies'] if model=='v35' else ['djinni','recruitment-dataset-job-descriptions']
    checked=set();found=[];catalog_ok=0
    known={'v35':['Textovic/hh_vacancy','alekseevpavel04/ru-it-vacancies'],
           'v40':['lang-uk/recruitment-dataset-job-descriptions-english']}
    entries=[{'id':n} for n in known[model]]
    for query in queries:
        try:
            rows=req_json('https://huggingface.co/api/datasets?'+urllib.parse.urlencode({'search':query,'limit':8}))
            if not isinstance(rows,list):continue
            catalog_ok+=1;entries.extend(rows[:8])
        except Exception:continue
    for x in entries:
        name=x.get('id','')
        if not re.fullmatch(r'[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+',name) or name in checked:continue
        checked.add(name)
        if name in ('alekseevpavel04/ru-it-vacancies','lang-uk/recruitment-dataset-job-descriptions-english'):continue
        if not target_match(model,name,x):continue
        try:
            meta=req_json('https://huggingface.co/api/datasets/'+name)
            if meta.get('private') or meta.get('gated') or not target_match(model,name,meta):continue
            card=meta.get('cardData') or {};tags=meta.get('tags') or []
            declared=card.get('license')
            license_keys=set([declared] if isinstance(declared,str) else [])
            license_keys.update(t[8:] for t in tags if isinstance(t,str) and t.startswith('license:'))
            lic=sorted(license_keys & HF_LICENSES)
            if not lic:continue
            info=req_json('https://datasets-server.huggingface.co/info?'+urllib.parse.urlencode({'dataset':name}))
        except Exception:continue
        if any(vacancy_columns(cols,model) for cols in schema_names(info)):
            # An independently measured fixed archive stays a limited old candidate; future revisions need a new date audit.
            note='Есть совместимая схема одной конфигурации, заявленная лицензия '+lic[0]+'. Фактический период, полнота, дедупликация, права на первоисточник и контрольные метки не проверены.'
            if name=='Textovic/hh_vacancy':
                note+=' Ранее проверенная версия: 9 752 строки, 18.03–30.05.2025; не непрерывный 2025–26 ряд.'
            if model=='v40' and re.search(r'recruitment-dataset-job-descriptions-(english|ukrainian)',name,re.I):
                note+=' Название совпадает с известным корпусом Djinni или его языковой версией; не считаем независимым источником.'
                status='Возможное зеркало/языковая версия'
            else:status='Схема подходит; период не проверен'
            found.append(source(model,name,HF_BASE+name,status,note+' Не допущен к обучению.'))
            if len(found)>=2:break
    return [source(model,'Hugging Face — каталог',HF_BASE,'Каталог проверен' if catalog_ok else 'Проверка не пройдена',
                   f'Ответили {catalog_ok}/{len(queries)} поисковых запросов; просмотрено {len(checked)} уникальных карточек, {len(found)} кандидатов с заявленной лицензией и подходящей схемой. Это не весь каталог и не доказательство новых меток.')]+found

def github_catalog(model):
    # Repository-search requires no execution of code and no download of raw vacancy records.
    qs={'v35':['hh.ru vacancies','trudvsem dataset'],
        'v40':['djinni dataset','djinni vacancies']}
    checked=0;candidates=[];seen=set()
    for q in qs[model]:
        try:
            data=req_json('https://api.github.com/search/repositories?'+urllib.parse.urlencode({'q':q+' fork:false','per_page':5}),gh=True)
            rows=data.get('items',[]);checked+=1
        except Exception:continue
        for item in rows[:5]:
            full=item.get('full_name','')
            if not re.fullmatch(r'[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+',full) or full in seen or item.get('private'):continue
            seen.add(full)
            lic=(item.get('license') or {}).get('spdx_id','')
            if not lic or lic in ('NOASSERTION','NONE'):continue
            try:
                contents=req_json('https://api.github.com/repos/'+full+'/contents',gh=True)
                files=[x.get('name','') for x in contents if isinstance(x,dict) and x.get('type')=='file' and str(x.get('name','')).lower().endswith(('.csv','.parquet','.jsonl','.zip'))]
                if not files:
                    dirs=[x.get('name') for x in contents if isinstance(x,dict) and x.get('type')=='dir' and x.get('name') in ('data','dataset','datasets')]
                    if dirs:
                        inner=req_json('https://api.github.com/repos/'+full+'/contents/'+dirs[0],gh=True)
                        files=[x.get('name','') for x in inner if isinstance(x,dict) and x.get('type')=='file' and str(x.get('name','')).lower().endswith(('.csv','.parquet','.jsonl','.zip'))]
                if files:
                    candidates.append(source(model,full,'https://github.com/'+full,'Файлы найдены; не допущены',
                        f'GitHub API подтвердил {len(files)} файлов данных; лицензия репозитория {lic} не доказывает права на первичные данные. Схема, период и независимые метки не подтверждены.'))
                    break
            except Exception:continue
        if candidates:break
    return [source(model,'GitHub — каталог репозиториев','https://github.com/search','Каталог проверен' if checked else 'Проверка не пройдена',
                   f'Ответили {checked}/{len(qs[model])} запросов; {len(seen)} уникальных репозиториев просмотрено, {len(candidates)} кандидатов с файлами и заявленной лицензией. Обучение не разрешено.')]+candidates

def kaggle_catalog():
    queries=['hh.ru','headhunter vacancies'];seen={};ok=0
    for q in queries:
        try:
            rows=req_json('https://www.kaggle.com/api/v1/datasets/list?'+urllib.parse.urlencode({'search':q,'page':1,'sortBy':'updated'}))
            if not isinstance(rows,list):continue
            ok+=1
            for x in rows[:15]:
                ref=x.get('ref','')
                if re.fullmatch(r'[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+',ref):seen[ref]=x
        except Exception:continue
    old=seen.get('lludop/data-nalyst-vacancies-on-headhunter-for-2023-2024')
    note=f'Ответили {ok}/{len(queries)} запросов, {len(seen)} уникальных карточек. Дата обновления карточки не является датой вакансий.'
    if old:note+=' Архив аналитиков 2023–24 уже использован; Apache 2.0 заявлена автором, права на hh.ru отдельно.'
    return source('v35','Kaggle — HH и HeadHunter','https://www.kaggle.com/datasets','Каталог проверен' if ok else 'Проверка не пройдена',note+' Сырые вакансии не скачаны; новых меток не подтверждено.')

def trudvsem_probe():
    endpoint='https://opendata.trudvsem.ru/api/v1/vacancies'
    try:
        # A single bounded response: output only public count/schema, no vacancy fields/contacts.
        d=req_json(endpoint+'?industry=InformationTechnology&limit=1')
        total=(d.get('meta') or {}).get('total')
        if type(total) is int and total>=0:
            return source('v35','Работа России — открытый API','https://trudvsem.ru/opendata/api','API доступен; не архив',
                f'Подтверждён счётчик выдачи: {total} записей IT (не число новых публикаций). Открытые данные Роструда, нужна атрибуция; API-снимок не восстанавливает прошлые закрытые объявления. Нет сопоставимых полных кварталов/меток.')
    except Exception:pass
    return source('v35','Работа России — открытый API','https://trudvsem.ru/opendata/api','Проверка не пройдена','Не удалось подтвердить свежий API-счётчик; историческая полнота не установлена.')

def datacite_probe():
    doi='10.17632/gkfx465zwk.1'
    try:
        a=req_json('https://api.datacite.org/dois/'+doi)['data']['attributes']
        rights=' '.join(str(x.get('rights',''))+' '+str(x.get('rightsUri','')) for x in a.get('rightsList',[]))
        title=' '.join(x.get('title','') for x in a.get('titles',[]))
        if a.get('doi','').lower()==doi and title:
            return source('v35','ТГУ / Mendeley Data — DOI','https://data.mendeley.com/datasets/gkfx465zwk/1','Метаданные DOI подтверждены',
                'Заявлено 575 957 записей за июнь 2022–ноябрь 2023; '+('CC BY 4.0 указана в DOI. ' if ('4.0' in rights and ('Creative' in rights or 'creativecommons.org' in rights)) else 'Лицензия в ответе DOI требует проверки. ')+'Сами файлы и уникальные вакансии не проверены; это старый архив, не контроль 2025–26.')
    except Exception:pass
    return source('v35','ТГУ / Mendeley Data — DOI','https://data.mendeley.com/datasets/gkfx465zwk/1','Проверка не пройдена','Метаданные DOI или доступ к архиву не подтверждены; файл не скачивался.')

def github_graph_probe(model):
    try:
        meta=req_json('https://api.github.com/repos/github/innovationgraph',gh=True)
        files=req_json('https://api.github.com/repos/github/innovationgraph/contents/data',gh=True)
        names={x.get('name') for x in files if isinstance(x,dict)}
        lic=(meta.get('license') or {}).get('spdx_id','')
        if {'developers.csv','languages.csv','topics.csv'}<=names and lic=='CC0-1.0':
            return source(model,'GitHub Innovation Graph','https://github.com/github/innovationgraph','Признаки найдены, не метки','Официальные квартальные агрегаты developers/languages/topics и CC0-1.0 подтверждены. Даты выпусков и точная mapping навыков нужны отдельно; это GitHub-активность, не годовые метки Stack Overflow.')
    except Exception:pass
    # Public manifest and README are an independent fallback for rate-limited GitHub REST.
    try:
        base='https://raw.githubusercontent.com/github/innovationgraph/main/'
        manifest=req_json(base+'datapackage.json')
        paths={x.get('path') for x in manifest.get('resources',[]) if isinstance(x,dict)}
        with urllib.request.urlopen(urllib.request.Request(base+'README.md',headers={'User-Agent':'Izlom-PIR-public-research/1.0'}),timeout=15) as r:readme=r.read(150000).decode('utf-8',errors='replace')
        if {'data/developers.csv','data/languages.csv','data/topics.csv'}<=paths and 'CC0-1.0' in readme:
            return source(model,'GitHub Innovation Graph','https://github.com/github/innovationgraph','Признаки найдены, не метки','Официальный manifest подтверждает developers/languages/topics и README — CC0-1.0. Это квартальная GitHub-активность, не годовые метки SO; нужны реальные даты исторических выпусков и mapping навыков.')
    except Exception:pass
    return source(model,'GitHub Innovation Graph','https://github.com/github/innovationgraph','Проверка не пройдена','Не подтверждены три агрегата и лицензия в официальном репозитории.')

def jetbrains_probe(model):
    url='https://www.jetbrains.com/lp/devecosystem-2024/'
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'Izlom-PIR-public-research/1.0'})
        with urllib.request.urlopen(req,timeout=15) as r:body=r.read(1_000_000).decode('utf-8',errors='replace')
        if '2024' in body and ('Developer Ecosystem' in body or 'developer-ecosystem' in body):
            return source(model,'JetBrains Developer Ecosystem','https://www.jetbrains.com/lp/devecosystem-2024/','Отчёт доступен; внешние признаки',
                'Проверен официальный отчёт 2024. Независимый опрос может дать дополнительные доли навыков, но вопросы и знаменатели отличаются от SO. Лицензию каждой волны, даты публикации и согласование названий проверять отдельно.')
    except Exception:pass
    return source(model,'JetBrains Developer Ecosystem',url,'Проверка не пройдена','Не подтверждён доступ отчёта. Нельзя считать новой обучающей меткой.')

def npm_multi_probe():
    from datetime import date,timedelta
    end=date.today().replace(day=1)-timedelta(days=1);start=end-timedelta(days=89)
    expect={(start+timedelta(days=i)).isoformat() for i in range(90)}
    valid=[]
    for pkg in ('vue','typescript','lodash'):
        try:
            d=req_json(f'https://api.npmjs.org/downloads/range/{start}:{end}/{pkg}')
            rows=d.get('downloads') or []
            if d.get('package')==pkg and len(rows)==90 and {r.get('day') for r in rows if type(r.get('downloads')) is int and r['downloads']>=0}==expect:valid.append(pkg)
        except Exception:continue
    return source('v37','npm — дополнительные пакеты','https://github.com/npm/registry/blob/main/docs/download-counts.md','Признаки найдены, не метки' if valid else 'Проверка не пройдена',
                  f'Непрерывное 90-дневное покрытие подтверждено для {len(valid)}/3 пакетов ({", ".join(valid) or "нет"}). Скачивания не заменяют пользователей, годовые метки SO обязательны; отдельный адаптер и условия повторного использования нужны.')

def community_probe():
    name='audiofreak7/stackoverflow-decline-panels-2026q3';url=HF_BASE+name
    try:
        d=req_json('https://huggingface.co/api/datasets/'+name)
        names={str(x.get('rfilename','')).rsplit('/',1)[-1] for x in d.get('siblings',[])}
        lic=(d.get('cardData') or {}).get('license')
        if {'tag_month.csv','site_month.csv'}<=names and lic=='cc-by-sa-4.0':
            return source('v38','Панель Stack Exchange 2026Q3',url,'Файлы найдены; старый источник',
                          'В публичной карточке подтверждены tag_month/site_month и CC BY-SA 4.0. Источник уже использован; новую временную отсечку, агрегаты и годовые метки SO необходимо проверить отдельно.')
    except Exception:pass
    return source('v38','Панель Stack Exchange 2026Q3',url,'Проверка не пройдена','Не подтверждены файлы/лицензия карточки; ранее известный архив не считается новым.')

def zenodo_probe():
    try:
        d=req_json('https://zenodo.org/api/records?'+urllib.parse.urlencode({'q':'Djinni recruitment dataset','size':5}))
        hits=d.get('hits',{}).get('hits',[])
        if isinstance(hits,list):
            return source('v40','Zenodo — научный каталог','https://zenodo.org/search?q=Djinni%20recruitment%20dataset','Каталог проверен',
                          f'API вернул {len(hits)} карточек по Djinni (до 5). Метаданные поиска не подтверждают новый непрерывный рынок, схему, лицензию файлов и контроль. Не допущены к обучению.')
    except Exception:pass
    return source('v40','Zenodo — научный каталог','https://zenodo.org/search?q=Djinni%20recruitment%20dataset','Проверка не пройдена','Ответ научного каталога не подтверждён.')

def find_sources(model=None):
    from concurrent.futures import ThreadPoolExecutor
    selected=[model] if model in MODEL_NEEDS else list(MODEL_NEEDS)
    out=[];extra=[];needs_survey=any(x in selected for x in ('v32','v32+','v37','v38'))
    with ThreadPoolExecutor(max_workers=6) as ex:
        survey=ex.submit(official_survey) if needs_survey else None
        jobs={m:ex.submit(f) for m,f in [('v35',telegram_probe),('v37',npm_probe),('v38',tags_probe),('v40',djinni_probe)] if m in selected}
        candidates={m:ex.submit(vacancy_candidates,m) for m in ('v35','v40') if m in selected}
        repos={m:ex.submit(github_catalog,m) for m in ('v35','v40') if m in selected}
        # Shared probes: one external request per source, cloned as explicitly model-related.
        graph=ex.submit(github_graph_probe,'v32') if any(m in selected for m in ('v32','v32+')) else None
        jet=ex.submit(jetbrains_probe,'v32') if any(m in selected for m in ('v32','v32+')) else None
        other={m:[ex.submit(f) for f in fs] for m,fs in {
              'v35':[kaggle_catalog,trudvsem_probe,datacite_probe],
              'v37':[npm_multi_probe],'v38':[community_probe],'v40':[zenodo_probe]}.items() if m in selected}
        for m in selected:
            if m in ('v32','v32+'):
                latest,detail=survey.result()
                out.append(source(m,'Stack Overflow Developer Survey',SO_BASE,'Новых меток нет' if latest and latest<=2026 else 'Требуется проверка',detail+' Требования: '+MODEL_NEEDS[m],key='auto' if latest and latest>2026 else 'survey-2016' if 'tech_do/tech_want' in detail else 'candidate'))
                for probe in (graph,jet):
                    obj=probe.result();extra.append({**obj,'model':m,'name':obj['name'].replace('v32:',m+':',1)})
            else:
                out.append(jobs[m].result())
                if m in ('v37','v38'):
                    latest,detail=survey.result()
                    extra.append(source(m,'Stack Overflow — годовые метки',SO_BASE,'Новых меток нет' if latest and latest<=2026 else 'Требуется проверка',detail,key='candidate'))
                if m in candidates:extra.extend(candidates[m].result())
                if m in repos:extra.extend(repos[m].result())
                extra.extend(f.result() for f in other.get(m,[]))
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
    if THRESHOLD is None:raise ValueError("Invalid threshold: expected integer 0..100")
    if THRESHOLD and not THRESHOLD_SUPPORTED:
        result("blocked","Порог уверенности поддержан только для v35 Telegram. Другие модели не изменены.",scope=MODEL_NEEDS[MODEL]);return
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
            result("completed", "Проведён ограниченный поиск по требованиям всех 6 моделей: GitHub, Hugging Face, Kaggle, официальные API и научные каталоги. Ни один непроверенный набор не допущен к автоматическому обучению.",sources=sources,scope="6 моделей · ограниченный поиск по публичным каталогам и официальным API; модельные метки отдельно от дополнительных признаков")
        else:
            result("blocked",f"{MODEL}: новый совместимый набор с независимыми метками пока не подтверждён. Поиск выполнен специально для этой модели. Требования: {MODEL_NEEDS[MODEL]}.",sources=sources,scope="Новые данные: схема, лицензия, временная совместимость и независимая проверка")
        return
    if MODEL=="v35":
        result("blocked","Исходный архив HH не включён в репозиторий; для честного повторного обучения нужен оригинальный проверенный ZIP SHA256 f06844… и разрешение на использование.",scope="РФ, аналитики, 2023–2024",sources=[source("v35","Kaggle HH Data Analyst Vacancies","https://www.kaggle.com/datasets/lludop/data-nalyst-vacancies-on-headhunter-for-2023-2024","Архив отсутствует","Лицензия автора Apache 2.0; права на исходные вакансии требуют проверки.")])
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
    return dict(n=len(rows),tp=tp,fp=fp,fn=fn,macro_f1=100*sum(v[3] for v in metrics.values())/3,
                accuracy=100*sum(y==p for y,p in zip(actual,pred))/len(rows),
                precision=100*tp/max(1,tp+fp),recall=100*tp/max(1,tp+fn),
                class_counts={k:{'correct':v[0],'total':v[0]+v[2]} for k,v in metrics.items()})
def pack_metric(x):
    def counts(k):
        d=x[k]
        return int(d.get("tp",d.get("found"))),int(d.get("fp",d.get("false"))),int(d.get("fn",d.get("missed")))
    tp,fp,fn=counts('declining')
    cs={k.upper():{'correct':counts(k)[0],'total':counts(k)[0]+counts(k)[2]} for k in ('declining','stable','rising')}
    return dict(n=int(x["n"]),tp=tp,fp=fp,fn=fn,macro_f1=100*float(x["macro_f1"]),accuracy=100*float(x["accuracy"]),
                precision=100*tp/max(1,tp+fp),recall=100*tp/max(1,tp+fn),class_counts=cs)

def train():
    if RESULT.exists():return
    if not STATE.exists():raise RuntimeError("Подготовка не завершена")
    st=json.loads(STATE.read_text());work=Path(st["work"]);py=st["python"]
    if st.get('adapter')=='telegram':
        try:
            run([py,ADAPTER,ROOT/'telegram.parquet',ROOT/'telegram-metrics.json','--catboost','--threshold',str(THRESHOLD)],work,1080,'telegram-v35-proxy-backtest')
            x=json.loads((ROOT/'telegram-metrics.json').read_text());m=x['all'][x['selected']]['test'];metrics={k:m[k] for k in ('n','tp','fp','fn','macro_f1','accuracy','precision','recall','class_counts','issued','abstained','coverage')}
        finally:(ROOT/'telegram.parquet').unlink(missing_ok=True)
        result('completed',f'Повторён отдельный эксперимент Telegram: {x["selected"]}, {m["unresolved"]} неопределённых меток. Это не исходная модель HH и не новый независимый тест.',scope='Telegram РФ · доля постов · 2025–09.2026; ранее проверенный архив',metrics=metrics,selected=x['selected'],dev_metrics=x['all'][x['selected']]['dev'],test_metrics=m,source_revision=x['source_revision'],source_sha256=x['source_sha256'],evaluation=x['evaluation'],dataset_info='Закреплённый агрегат 494 недели, 473 навыка; не вакансии HH. Порог max probability, отказ не означает стабильность. Артефакт модели для Render не создан.',sources=[telegram_probe()]);return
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
