(function(root,factory){const v=factory();if(typeof module==='object')module.exports=v;else root.RecutCatalog=v;})(globalThis,function(){
'use strict';
const courses=[
 {id:'stepik-sql',skill:'sql',title:'Интерактивный тренажёр по SQL',provider:'Stepik',lang:'RU',kind:'Курс-тренажёр',url:'https://stepik.org/course/63054/promo',why:'Практика SQL-запросов: начни с выборок и дойди до объединения таблиц.'},
 {id:'sql-academy',skill:'sql',title:'Тренажёр SQL',provider:'SQL Academy',lang:'RU',kind:'Практика',url:'https://sql-academy.org/ru/trainer',why:'Самостоятельные задачи в браузере для закрепления SQL.'},
 {id:'kaggle-python',skill:'python',title:'Python',provider:'Kaggle Learn',lang:'EN',kind:'Курс',url:'https://www.kaggle.com/learn/python',why:'Введение в Python с упражнениями. Подходит перед pandas.'},
 {id:'kaggle-pandas',skill:'pandas',title:'Pandas',provider:'Kaggle Learn',lang:'EN',kind:'Курс',url:'https://www.kaggle.com/learn/pandas',why:'Практика работы с датафреймами: фильтры, группировки, пропуски и объединение.'},
 {id:'ms-prepare-bi',skill:'power bi',title:'Prepare data for analysis with Power BI',provider:'Microsoft Learn',lang:'EN',kind:'Учебный маршрут',url:'https://learn.microsoft.com/en-us/training/paths/prepare-data-power-bi/',why:'Для подготовки и преобразования данных перед построением отчёта.'},
 {id:'ms-design-bi',skill:'power bi',title:'Design effective reports in Power BI',provider:'Microsoft Learn',lang:'EN',kind:'Учебный маршрут',url:'https://learn.microsoft.com/en-us/training/paths/power-bi-effective/',why:'Для дизайна и построения отчётов после подготовки данных.'},
 {id:'stepik-stats',skill:'statistics',title:'Основы статистики',provider:'Stepik',lang:'RU',kind:'Курс',url:'https://stepik.org/course/76/promo',why:'База по описательной статистике и проверке гипотез.'},
 {id:'khan-stats',skill:'statistics',title:'Statistics and probability',provider:'Khan Academy',lang:'EN',kind:'Курс',url:'https://www.khanacademy.org/math/statistics-probability',why:'Дополнительные упражнения по вероятности и статистике.'},
 {id:'github-skills',skill:'git',title:'GitHub Skills',provider:'GitHub',lang:'EN',kind:'Учебные упражнения',url:'https://skills.github.com/',why:'Практические упражнения по GitHub и работе с репозиториями.'},
 {id:'kaggle-viz',skill:'visualization',title:'Data Visualization',provider:'Kaggle Learn',lang:'EN',kind:'Курс',url:'https://www.kaggle.com/learn/data-visualization',why:'Практика построения визуализаций для анализа данных.'},
 {id:'hbr-ab',skill:'a/b',title:'A Refresher on A/B Testing',provider:'Harvard Business Review',lang:'EN',kind:'Статья, не курс',url:'https://hbr.org/2017/06/a-refresher-on-ab-testing',why:'Обзор принципов A/B-тестов. Для практики понадобится отдельное упражнение.'}
];
const direct=new Map([
 ['sql','sql'],['postgresql','sql'],['postgres','sql'],['python','python'],['питон','python'],
 ['pandas','pandas'],['power bi','power bi'],['dax','power bi'],['power query','power bi'],['bi','power bi'],
 ['statistics','statistics'],['статистика','statistics'],['git','git'],['github','git'],['визуализация','visualization'],
 ['data visualization','visualization'],['visualization','visualization'],['a/b','a/b'],['а/б','a/b'],['ab тест','a/b'],['a/b тест','a/b']
]);
function normalize(s){return s.trim().toLowerCase().replace(/ё/g,'е');}
const anchors={
 sql:/sql|select|join|запрос|реляци|баз[аеуы] данн|группиров/,
 python:/питон|python|скрипт|программ|синтакс|scripting|programming/,
 pandas:/pandas|датафрейм|dataframe|csv|пропуск|таблиц|чистить таблич/,
 'power bi':/power bi|дашборд|dax|отчет|power query|dashboard|показател/,
 statistics:/статист|гипотез|вероятност|значимост|доверительн|probability|hypothes|confidence interval/,
 git:/git|коммит|ветк|репозитор|верси[йия]|версионир|commit|repositor/,
 visualization:/визуализ|диаграм|график|matplotlib|seaborn|chart|plot/
};
const decoded=new WeakMap();
function weights(model){
 if(!decoded.has(model))decoded.set(model,model.arrays.map(([scale,str])=>Float64Array.from(atob(str),ch=>{const x=ch.charCodeAt(0);return scale*(x>127?x-256:x);})));
 return decoded.get(model);
}
function probabilities(s,model){
 const x=new Float64Array(model.d), terms=normalize(s).match(/[a-z0-9а-я]+/g)||[];
 if(!terms.length)return [];
 for(const t of terms){
  const w='^'+t+'$';
  for(let k=0;k<w.length-2;k++){
   let hash=2166136261;
   for(let j=k;j<k+3;j++)hash=Math.imul(hash^w.charCodeAt(j),16777619)>>>0;
   x[hash%model.d]++;
  }
 }
 const divisor=Math.sqrt(x.reduce((a,b)=>a+b*b,0))||1;
 const [a,b,c,d]=weights(model), hidden=b.slice(), out=d.slice();
 for(let i=0;i<model.d;i++)if(x[i])for(let h=0;h<model.h;h++)hidden[h]+=x[i]*a[i*model.h+h]/divisor;
 for(let h=0;h<model.h;h++)for(let i=0;i<out.length;i++)out[i]+=Math.tanh(hidden[h])*c[h*out.length+i];
 const max=Math.max(...out), exp=Array.from(out,v=>Math.exp(v-max)), sum=exp.reduce((a,b)=>a+b,0);
 const ranking=exp.map((x,i)=>({label:model.labels[i],score:x/sum})).sort((a,b)=>b.score-a.score);
 return ranking;
}
function classify(s,model){
 const list=probabilities(s,model),label=list[0]?.label;
 return (normalize(s).match(/[a-z0-9а-я]+/g)||[]).length>=2&&anchors[label]?.test(normalize(s))&&list[0].score>=.59&&list[0].score-list[1].score>=.19?label:null;
}
function recommend(input,model){
 const typed=[...new Set(input.slice(0,160).split(/[|,;\n]+/).map(normalize).filter(Boolean))].slice(0,8);
 const list=[],unknown=[],resolved=[];
 for(const text of typed){
  const exclusion=/(^| )не +(хочу|нуж|ищ|предлаг|интерес|надо|рекоменду)|(^| )без +/.test(text);
  const label=exclusion?null:direct.get(text)||classify(text,model);
  if(!label){unknown.push(text);continue;}
  if(!resolved.some(x=>x.label===label)){
   resolved.push({input:text,label,neural:!direct.has(text)});
   list.push(...courses.filter(c=>c.skill===label));
  }
 }
 return {list,unknown,resolved};
}
return {courses,classify,recommend,probabilities};
});
