/* Exact, local, bounded plan solver. No network or third-party packages. */
(function(root,factory){const api=factory();if(typeof module==='object')module.exports=api;else root.Recut=api;})(globalThis,function(){
'use strict';
const fail=m=>{throw new Error(m);};
const norm=s=>s.trim().toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ');
const tokens=s=>[...new Set(s.split('|').map(norm).filter(Boolean))].sort();
function csv(raw,expected,max){
  if(typeof raw!=='string'||raw.length>750000)fail('Файл больше 750 тысяч символов.');
  const s=raw.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n');
  const first=s.split('\n')[0];const sep=first.includes(';')?';':',';
  let out=[], row=[], field='', quoted=false, ended=false;
  for(let i=0;i<=s.length;i++){
    const c=s[i]??'\n';
    if(quoted){
      if(i===s.length)fail('В CSV не закрыта кавычка.');
      if(c==='"'){if(s[i+1]==='"'){field+='"';i++;}else{quoted=false;ended=true;}}
      else field+=c;
    }else if(c===sep||c==='\n'){
      row.push(field.trim());field='';ended=false;
      if(c==='\n'){if(row.some(Boolean))out.push(row);row=[];if(out.length>max+1)fail('Слишком много строк: максимум '+max+'.');}
    }else if(ended)fail('Лишний символ после закрывающей кавычки.');
    else if(c==='"'){if(field)fail('Некорректная кавычка в CSV.');quoted=true;}
    else field+=c;
  }
  if(out.length<2)fail('В CSV нет строк с данными.');
  const h=out.shift().map(norm);
  if(h.length!==expected.length||new Set(h).size!==h.length||expected.some(x=>!h.includes(x)))fail('Ожидаемые столбцы: '+expected.join(', ')+'.');
  return out.map((r,i)=>{
    if(r.length!==h.length)fail('Строка '+(i+2)+': неверное количество полей.');
    return Object.fromEntries(h.map((k,j)=>[k,r[j]]));
  });
}
function readPlan(raw){
  const r=csv(raw,['id','name','hours','status','teaches','requires'],24);
  const seen=new Set();
  return r.map((x,i)=>{
    if(!/^[a-zA-Z0-9._-]{1,48}$/.test(x.id)||seen.has(x.id))fail('Модули: недопустимый или повторный id, строка '+(i+2)+'.');
    seen.add(x.id);
    const hours=Number(x.hours), teaches=tokens(x.teaches), requires=tokens(x.requires);
    if(!x.name||x.name.length>110||!Number.isInteger(hours)||hours<1||hours>400||!teaches.length||!['fixed','current','candidate'].includes(x.status))
      fail('Модули: проверь название, часы, статус и навыки, строка '+(i+2)+'.');
    return {...x,hours,teaches,requires};
  });
}
function readJobs(raw){
  const r=csv(raw,['id','cohort','group','skills'],1500);
  const byId=new Map();let duplicates=0;
  for(const [i,x] of r.entries()){
    if(!x.id||x.id.length>64||!['fit','check'].includes(x.cohort)||!x.group||x.group.length>48)
      fail('Вакансии: проверь id, группу и fit/check, строка '+(i+2)+'.');
    const skills=tokens(x.skills);
    if(!skills.length)fail('Вакансии: пустой набор навыков, строка '+(i+2)+'.');
    const value={...x,skills};
    if(byId.has(x.id)){
      const y=byId.get(x.id);
      if(y.cohort!==x.cohort||y.group!==x.group||y.skills.join('|')!==skills.join('|'))
        fail('ID '+x.id+' повторён с другим содержимым или в двух выборках.');
      duplicates++;
    }else byId.set(x.id,value);
  }
  const rows=[...byId.values()];
  if(!rows.some(x=>x.cohort==='fit'))fail('Добавь как минимум одну строку в выборку fit.');
  if(new Set(rows.map(x=>x.group)).size>20)fail('Максимум 20 групп вакансий.');
  return {rows,duplicates};
}
function solve(plan,jobs,opts={}){
  const budget=Number(opts.budget);
  if(!Number.isInteger(budget)||budget<1||budget>2000)fail('Лимит должен быть целым числом от 1 до 2000.');
  const fixed=plan.filter(m=>m.status==='fixed'), elective=plan.filter(m=>m.status!=='fixed');
  if(elective.length>13)fail('Максимум 13 заменяемых и новых модулей вместе.');
  const keys=[...new Set(plan.flatMap(m=>[...m.teaches,...m.requires]))];
  if(keys.length>28)fail('Максимум 28 разных навыков в учебном плане.');
  const flags=new Map(keys.map((k,i)=>[k,1<<i]));
  const mask=keys=>keys.reduce((a,k)=>a|(flags.get(k)||0),0);
  const modules=plan.map(m=>({...m,t:mask(m.teaches),r:mask(m.requires)}));
  const indices=new Map(modules.map(m=>[m.id,m]));
  const base=modules.filter(m=>m.status!=='candidate');
  if(!base.length)fail('В плане нет ни одного текущего или обязательного модуля.');
  const ordered=arr=>{
    let skills=0,list=[],left=arr.slice();
    while(left.length){
      const idx=left.findIndex(m=>(skills&m.r)===m.r);
      if(idx<0)return null;
      const m=left.splice(idx,1)[0];skills|=m.t;list.push(m);
    }
    return {skills,list};
  };
  const b=ordered(base);
  if(!b)fail('Текущий план не проходит проверку зависимостей: сначала исправь требования к модулям.');
  const prepared=jobs.rows.map(j=>({...j,mask:mask(j.skills),known:j.skills.every(k=>flags.has(k))}));
  const training=prepared.filter(x=>x.cohort==='fit'), holdout=prepared.filter(x=>x.cohort==='check');
  const matches=(j,s)=>j.known&&(s&j.mask)===j.mask;
  const hours=arr=>arr.reduce((s,m)=>s+m.hours,0);
  const currentHours=hours(base);
  const before=Object.fromEntries([...new Set(training.map(x=>x.group))].map(k=>[k,0]));
  for(const j of training)if(matches(j,b.skills))before[j.group]++;
  const cached=new Map();
  function coverage(s){
    if(cached.has(s))return cached.get(s);
    const counts=new Map(Object.keys(before).map(k=>[k,0]));let n=0;
    for(const j of training)if(matches(j,s)){n++;counts.set(j.group,counts.get(j.group)+1);}
    const allowed=!opts.guard||[...counts].every(([k,v])=>v>=before[k]);
    const v={n,allowed};cached.set(s,v);return v;
  }
  const baseIds=new Set(base.map(x=>x.id)), baseScore=coverage(b.skills).n;
  const top=[];let feasible=0, viable=0, evals=0;
  const f=fixed.map(m=>indices.get(m.id)), e=elective.map(m=>indices.get(m.id));
  const cmp=(a,b)=>b.fit-a.fit||a.edits-b.edits||a.hours-b.hours||(a.key<b.key?-1:a.key>b.key?1:0);
  for(let bits=0;bits<2**e.length;bits++){
    const selected=[...f,...e.filter((_,i)=>bits&(1<<i))];
    if(!selected.length)continue;
    const h=hours(selected);
    if(h>budget)continue;
    const o=ordered(selected);
    if(!o)continue;
    feasible++;
    const c=coverage(o.skills);evals++;
    if(!c.allowed)continue;
    viable++;
    const ids=new Set(selected.map(m=>m.id));
    const add=selected.filter(m=>!baseIds.has(m.id)); const remove=base.filter(m=>!ids.has(m.id));
    if(!add.length&&!remove.length)continue;
    const v={fit:c.n,edits:add.length+remove.length,hours:h,key:[...ids].sort().join('|'),add,remove,order:o.list,skills:o.skills};
    const same=top.findIndex(x=>x.skills===v.skills);
    if(same>=0){if(cmp(v,top[same])>=0)continue;top.splice(same,1);}
    top.push(v);top.sort(cmp);if(top.length>3)top.pop();
  }
  // Compute check metrics only after shortlist selection and never use them to order it.
  function evidence(list,s){
    const groups=new Map();
    const rows=list.map(j=>{
      const was=matches(j,b.skills),now=matches(j,s);
      if(!groups.has(j.group))groups.set(j.group,{name:j.group,total:0,before:0,after:0});
      const g=groups.get(j.group);g.total++;g.before+=Number(was);g.after+=Number(now);
      return {id:j.id,group:j.group,skills:j.skills,was,now};
    });
    return {total:list.length,before:rows.filter(r=>r.was).length,after:rows.filter(r=>r.now).length,
      gain:rows.filter(r=>!r.was&&r.now),loss:rows.filter(r=>r.was&&!r.now),groups:[...groups.values()]};
  }
  const options=top.map(v=>({...v,fitProof:evidence(training,v.skills),checkProof:evidence(holdout,v.skills)}));
  return {budget,guard:Boolean(opts.guard),currentHours,baseScore,training:training.length,holdout:holdout.length,
    baselineHeld:evidence(holdout,b.skills).before,feasible,viable,evals,duplicates:jobs.duplicates,
    unknown:{fit:training.filter(x=>!x.known).length,check:holdout.filter(x=>!x.known).length},
    recommendation:options.length&&(options[0].fit>baseScore||currentHours>budget)?0:null,options};
}
return {readPlan,readJobs,solve};
});
