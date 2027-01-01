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

ROOT = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / ("pir-ml-" + os.environ.get("PIR_JOB_ID", "local-test"))
STATE = ROOT / "state.json"
RESULT = ROOT / "result.json"
MODEL = os.environ.get("PIR_MODEL", "v32+")
KIND = os.environ.get("PIR_KIND", "search")
DATASET = os.environ.get("PIR_DATASET", "new")
JOB = os.environ.get("PIR_JOB_ID", "local-test")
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
    payload=dict(id=JOB,model=MODEL,kind=KIND,dataset=DATASET,state=state,message=message,**data)
    RESULT.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf-8")
    print("PIR stage:",state,flush=True)

def req_json(url, gh=False):
    headers={"User-Agent":"Izlom-PIR-public-research/1.0","Accept":"application/json"}
    if gh and os.environ.get("GH_TOKEN"):
        headers["Authorization"]="Bearer "+os.environ["GH_TOKEN"]
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=22) as r:
        return json.loads(r.read(2_000_000))

def find_sources():
    # Metadata discovery only. No raw personal records or unexplained licence reuse.
    sources=[]
    seen=set()
    queries=["hh vacancy","IT job vacancies","developer survey","skill demand"]
    for query in queries:
        try:
            url="https://huggingface.co/api/datasets?"+urllib.parse.urlencode({"search":query,"limit":5,"sort":"lastModified","direction":-1})
            rows=req_json(url)
            for x in rows if isinstance(rows,list) else []:
                name=x.get("id")
                if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+",name) or name in seen:
                    continue
                seen.add(name)
                tags=[a for a in x.get("tags",[]) if isinstance(a,str) and a.startswith("license:")]
                licence=", ".join(tags) or "лицензия не установлена"
                date=str(x.get("lastModified") or "не указана")[:10]
                if licence=="лицензия не установлена":continue
                sources.append(dict(name=name,url="https://huggingface.co/datasets/"+name,status="Кандидат: метаданные",detail=f"{licence}; обновление карточки {date}. Даты наблюдений и разметку ещё нужно проверить."))
                if len(sources)>=8:return sources
        except (URLError,ValueError,TypeError,TimeoutError):pass
    if len(sources)<8:
        try:
            q=urllib.parse.urlencode({"q":"vacancy dataset skills historical","sort":"updated","per_page":5})
            data=req_json("https://api.github.com/search/repositories?"+q,gh=True)
            for x in data.get("items",[]):
                path=x.get("full_name")
                licence=(x.get("license") or {}).get("spdx_id")
                if not path or path in seen or not licence or licence=="NOASSERTION":continue
                seen.add(path);sources.append(dict(name=path,url="https://github.com/"+path,status="Кандидат: метаданные",detail=f"{licence}; необходимо проверить покрытие, даты и право на исходные данные."))
                if len(sources)>=8:break
        except (URLError,ValueError,TypeError,TimeoutError):pass
    return sources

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

def prepare():
    if not re.fullmatch(r"[a-zA-Z0-9_-]{5,80}",JOB) or MODEL not in PINS or KIND not in ("search","train") or DATASET not in ("new","existing"):
        raise ValueError("Invalid job parameters")
    if KIND=="search" or DATASET=="new":
        sources=find_sources()
        if KIND=="search":
            result("completed" if sources else "no_new_data","Найдены карточки источников; архивы и временная совместимость ещё не подтверждены." if sources else "Подходящих карточек источников в доступных результатах не найдено.",sources=sources,scope="Метаданные открытых источников; не обучающая выборка")
        else:
            result("blocked","Не найден заранее верифицированный новый набор с метками, совместимый с этой моделью. Подстановка произвольных данных исказит качество. Кандидаты отправлены на проверку.",sources=sources,scope="Новые данные: необходима проверка схемы, лицензии и независимого временного контроля")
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
