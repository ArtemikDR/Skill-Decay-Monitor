"""Train an offline, domain-limited token classifier. No vacancy data used."""
import base64
import collections
import json
from pathlib import Path
import re
import numpy as np

CLASSES={
"sql":"sql;выборки запросами;связать таблицы в базе;запросы к базам данных;объединить сведения из нескольких таблиц;join и group by;табличные данные в postgres;реляционная база;оконные функции;write database queries;relational database joins;group records in sql;фильтровать строки через select;агрегаты sql",
"python":"python;питон с нуля;начать писать программы;автоматизировать задачу скриптом;изучить язык python;функции и циклы;синтаксис языка;списки и словари в коде;learn python programming;basic scripting;variables loops and functions;не знаю как начать программировать;использовать скрипты;введение в программирование",
"pandas":"pandas;обрабатывать датафреймы;очистка данных в питоне;убрать пропуски в csv;загрузка таблицы в python;группировка датафрейма;соединять датафреймы;clean messy data in python;dataframe merge and groupby;read csv into a dataframe;таблицы в питоне;обработка пропусков с pandas;пересобрать таблицу данными из csv;чистить таблички через питон",
"power bi":"power bi;дашборды в power bi;бизнес отчеты и графики;построить интерактивный отчет;модели данных dax;отчет для руководителя;вывести показатели на дашборд;подготовка данных в power query;build a power bi dashboard;business intelligence visual reports;interactive kpi report;визуализировать метрики компании;интерактивная панель показателей;делать bi отчеты",
"statistics":"statistics;статистика;проверка гипотез;как отличить эффект от случайности;доверительные интервалы;вероятность и выборки;разобраться в значимости;анализ эксперимента;выборочная средняя;learn probability and inference;test statistical hypotheses;calculate confidence intervals;математическая статистика;значимость результата выборки",
"git":"git;контроль версий;откатить изменения кода;работать с ветками;commit и pull request;как хранить историю правок;научиться работать с github;версионирование проекта;merge repository branches;version control workflows;manage commits and branches;командная работа с репозиторием;проверять различия коммитов;сохранять историю изменений",
"visualization":"data visualization;визуализация данных;графики на python;рисовать понятные диаграммы;подобрать правильный график;построить график seaborn;визуально представить распределение;объяснять данные картинками;charts and plots in python;learn to make data visualizations;plot distributions and trends;показать динамику на графике;отображать числа на диаграммах;рисовать графики matplotlib",
"outside":"безопасность сетей;дизайн логотипа;техника речи;английский язык;настройка компьютера;linux администрирование;готовить еду;музыка и гитара;медицина;физика;сделать игру;canvas drawing;network security;sports training;управление складом;3d моделирование;психология;hand lettering;принципы фотографии;маркетинг и реклама;менеджмент;инвестиции;настройка сервера;обучение вождению;сетевые протоколы;поиск работы"
}
HELD={
"sql":"как писать запросы в реляционной базе",
"python":"научиться писать скрипты на питоне",
"pandas":"группировать и чистить датафреймы",
"power bi":"научиться собирать интерактивные дашборды",
"statistics":"хочу проверять статистические гипотезы",
"git":"как пользоваться ветками и коммитами",
"visualization":"строить диаграммы в matplotlib",
"outside":"repairing a car"
}
D,H=384,20
def features(s):
    v=np.zeros(D)
    for word in re.findall(r"[a-z0-9а-я]+",s.lower().replace("ё","е")):
        w="^"+word+"$"
        for k in range(len(w)-2):
            h=2166136261
            for c in w[k:k+3]: h=((h^ord(c))*16777619)&0xffffffff
            v[h%D]+=1
    return v / max(1,np.linalg.norm(v))

rng=np.random.default_rng(2160)
labels=list(CLASSES)
x=np.array([features(s) for value in CLASSES.values() for s in value.split(";")])
y=np.eye(len(labels))[[i for i,value in enumerate(CLASSES.values()) for _ in value.split(";")]]
a=rng.normal(0,.15,(D,H));b=np.zeros(H);c=rng.normal(0,.14,(H,len(labels)));d=np.zeros(len(labels))
for _ in range(600):
    h=np.tanh(x@a+b); logits=h@c+d
    prob=np.exp(logits-logits.max(axis=1,keepdims=True));prob/=prob.sum(axis=1,keepdims=True)
    dz=(prob-y)/len(y); dh=(dz@c.T)*(1-h*h)
    a-=.8*(x.T@dh+.00025*a);b-=.8*dh.sum(axis=0);c-=.8*(h.T@dz+.00025*c);d-=.8*dz.sum(axis=0)
def pack(arr):
    scale=np.max(np.abs(arr))/127 or 1
    return [float(scale),base64.b64encode(np.rint(arr/scale).astype("int8").tobytes()).decode()]
weights=dict(d=D,h=H,labels=labels,arrays=[pack(i) for i in [a,b,c,d]],examples=len(y))
dest=Path(__file__).resolve().parents[1]/"dashboard/static/recut/advisor-model.js"
dest.write_text("/* Reproducible, quantized domain classifier; see scripts/train_recut_advisor.py. */\n(function(v){if(typeof module==='object')module.exports=v;else globalThis.RecutAdvisorModel=v;})("+json.dumps(weights,separators=(",",":"))+");\n",encoding="utf-8")
for k, phrase in HELD.items():
    out=np.tanh(features(phrase)@a+b)@c+d
    print(k,"=>",labels[out.argmax()])
