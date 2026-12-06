(function(root,factory){const v=factory();if(typeof module==='object')module.exports=v;else root.RecutWorkspace=v;})(globalThis,function(){
'use strict';
const normalize=s=>s.trim().toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ');
const bad=m=>{throw new Error(m);};
const id=/^[a-zA-Z0-9._-]{1,48}$/;
const delim=/[;,"\r\n]/;
function encode(s){s=String(s??'');return delim.test(s)?'"'+s.replaceAll('"','""')+'"':s;}
const toCsv=(headers,rows)=>[headers.join(';'),...rows.map(r=>r.map(encode).join(';'))].join('\n');
const clean=(rows,safe)=>safe?rows.map(r=>r.map(safeCell)):rows;
const planCsv=(rows,safe=false)=>toCsv(['id','name','hours','status','teaches','requires'],clean(rows.map(m=>[m.id,m.name,m.hours,m.status,m.teaches.join('|'),m.requires.join('|')]),safe));
const jobsCsv=(rows,safe=false)=>toCsv(['id','cohort','group','skills'],clean(rows.map(j=>[j.id,j.cohort,j.group,j.skills.join('|')]),safe));
function aliases(text){
  if(text.length>8000)bad('Словарь не должен быть больше 8000 символов.');
  const rules=new Map();
  for(const [i,row] of text.split(/\r?\n/).entries()){
    if(!row.trim())continue;
    const a=row.split('=').map(normalize);
    if(a.length!==2||a.some(k=>!k||k.length>64||k.includes('|')))bad('Строка '+(i+1)+': укажи «вариант = каноническое имя».');
    if(a[0]===a[1])continue;
    if(rules.has(a[0])&&rules.get(a[0])!==a[1])bad('У слова «'+a[0]+'» два разных значения.');
    rules.set(a[0],a[1]);
  }
  function canonical(s){
    const trail=new Set();
    while(rules.has(s)){
      if(trail.has(s))bad('Цикл в словаре около «'+s+'».');
      trail.add(s);s=rules.get(s);
    }
    return s;
  }
  for(const key of rules.keys())canonical(key);
  const skills=list=>[...new Set(list.map(canonical))].sort();
  return {count:rules.size,plan:p=>p.map(m=>({...m,teaches:skills(m.teaches),requires:skills(m.requires)})),
    jobs:j=>({...j,rows:j.rows.map(r=>({...r,skills:skills(r.skills)}))})};
}
function quality(plan,jobs){
  const known=new Set(plan.flatMap(m=>m.teaches)), unseen=new Map();
  const bundles={fit:new Set(),check:new Set()};
  for(const r of jobs.rows){
    bundles[r.cohort].add(r.group+'\u001f'+[...r.skills].sort().join('|'));
    for(const s of r.skills)if(!known.has(s))unseen.set(s,(unseen.get(s)||0)+1);
  }
  return {known:known.size,unknown:[...unseen].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'ru')),
    fitBundles:bundles.fit.size,checkBundles:bundles.check.size,
    sharedBundles:[...bundles.check].filter(b=>bundles.fit.has(b)).length};
}
function project(raw){
  if(!raw||raw.v!==1)bad('Неизвестный формат проекта.');
  const limits={name:90,plan:750000,jobs:750000,origin:180,alias:8000};
  const data={v:1};
  for(const [k,max] of Object.entries(limits)){
    if(typeof raw[k]!=='string'||raw[k].length>max)bad('Неверное или слишком длинное поле: '+k+'.');
    data[k]=raw[k];
  }
  if(!Number.isInteger(raw.budget)||raw.budget<1||raw.budget>2000||typeof raw.guard!=='boolean')bad('В проекте неверный лимит или переключатель.');
  return {...data,budget:raw.budget,guard:raw.guard};
}
function scenario(title,origin,result,v,isDemo,method='Больше совпадений'){
  return {title:String(title).slice(0,90)||'Без названия',origin:String(origin).slice(0,180),isDemo,method,budget:result.budget,
    guard:result.guard,hours:v.hours,changes:{add:v.add.map(x=>x.name),remove:v.remove.map(x=>x.name)},
    fit:{before:v.fitProof.before,after:v.fitProof.after,total:v.fitProof.total,loss:v.fitProof.loss.length},
    check:{before:v.checkProof.before,after:v.checkProof.after,total:v.checkProof.total,loss:v.checkProof.loss.length}};
}
function patch(plan,raw){
  const m={...raw};if(!id.test(m.id)||!m.name.trim())bad('Нужны уникальный ID латиницей и название модуля.');
  for(const k of ['teaches','requires'])m[k]=[...new Set(m[k].split('|').map(normalize).filter(Boolean))].sort();
  const pos=plan.findIndex(x=>x.id===m.id);
  if(pos>=0)return plan.map((x,i)=>i===pos?m:x);
  return [...plan,m];
}
function safeCell(x){const s=String(x??'');return /^[\s]*[=+@-]|^[\t\r\n]/.test(s)?"'"+s:s;}
function evidenceCsv(v){
  const rows=[];
  for(const [cohort,p] of [['fit',v.fitProof],['check',v.checkProof]])
    for(const [state,items] of [['added',p.gain],['lost',p.loss]])for(const j of items)
      rows.push([cohort,state,j.id,j.group,j.skills.join('|')].map(safeCell));
  return toCsv(['cohort','change','id','group','skills'],rows);
}
return {aliases,quality,project,scenario,patch,toCsv,planCsv,jobsCsv,evidenceCsv};
});
