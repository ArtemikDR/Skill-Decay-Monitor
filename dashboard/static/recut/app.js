'use strict';
const by=id=>document.getElementById(id);
const el=(tag,text,klass)=>{const a=document.createElement(tag);if(text!==undefined)a.textContent=text;if(klass)a.className=klass;return a;};
const signed=n=>n>0?'+'+n:String(n);
const pair=(n,d)=>d?n+' из '+d:'нет выборки';
const pp=(a,b,n)=>n?(new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1,signDisplay:'exceptZero'})).format((b-a)*100/n)+' п. п.':'';
let result=null,selected=0,isDemo=false,activeInputs=null;
const original=window.RECUT_DEMO;
const openedReviews=new Map();
let rawReviewKeys=null;
function reviewRecord(){return rawReviewKeys&&openedReviews.get(rawReviewKeys.cohort);}
function primaryReviewed(r,v){
  const record=reviewRecord();
  return Boolean(record&&v===r.options[0]&&record.candidate===rawReviewKeys.candidate);
}
function canSeeCheck(r,v){return isDemo||primaryReviewed(r,v);}
function publicOption(r,v){
  return canSeeCheck(r,v)?v:{...v,checkProof:{total:0,before:0,after:0,gain:[],loss:[],groups:[]}};
}
const hasDemo=(p,j)=>p===original.plan||j===original.jobs||/^demo-(fit|check)-/m.test(j);
function clear(){
  result=null;activeInputs=null;rawReviewKeys=null;by('export').disabled=true;by('headline').textContent='';
  for(const id of ['metrics','options','details'])by(id).replaceChildren();
  if(by('budgetBox'))by('budgetBox').hidden=true;
  window.dispatchEvent(new Event('recut:clear'));
}
function stale(){
  clear();by('headline').textContent='Данные изменились. Нажми «Сравнить планы», чтобы пересчитать.';
  by('error').hidden=true;
  const demoPart=hasDemo(by('planRaw').value,by('jobRaw').value);
  by('mode').textContent=demoPart?'ЕСТЬ ВЫМЫШЛЕННЫЕ ДАННЫЕ':'ПОЛЬЗОВАТЕЛЬСКИЕ ДАННЫЕ';
}
function run(){
  clear();by('error').hidden=true;
  try{
    const p=by('planRaw').value,j=by('jobRaw').value;
    isDemo=hasDemo(p,j);
    by('mode').textContent=p===original.plan&&j===original.jobs?'ДЕМО · ВЫМЫШЛЕННЫЕ ДАННЫЕ':isDemo?'ЕСТЬ ВЫМЫШЛЕННЫЕ ДАННЫЕ':'ПОЛЬЗОВАТЕЛЬСКИЕ ДАННЫЕ';
    const map=RecutWorkspace.aliases(by('aliases').value);
    const rawJobs=Recut.readJobs(j);
    const plan=map.plan(Recut.readPlan(p)),jobs=map.jobs(rawJobs);
    activeInputs={plan,jobs};
    result=Recut.solve(plan,jobs,{budget:by('budget').value,guard:by('guard').checked});
    if(result.options[0]){
      const fitKey=JSON.stringify(rawJobs.rows.filter(x=>x.cohort==='fit').map(x=>[x.id,x.group,x.skills]).sort());
      rawReviewKeys={cohort:RecutRelease.cohortKey(rawJobs),candidate:RecutRelease.candidateKey(result,result.options[0],plan,fitKey+'\n'+by('aliases').value)};
    }
    selected=0;render();
  }catch(e){by('error').textContent=e.message;by('error').hidden=false;}
}
function metric(label,value,desc){
  const card=el('div',undefined,'metric');
  card.append(el('p',label),el('strong',value),el('p',desc));return card;
}
function column(title,items){
  const panel=el('article',undefined,'panel');
  panel.append(el('h3',title));
  if(items.length===0)panel.append(el('p','Нет изменений'));
  else{
    const list=el('ul');
    for(const m of items)list.append(el('li',m.name+' · '+m.hours+' ч'));
    panel.append(list);
  }
  return panel;
}
function evidenceRows(label,rows){
  const box=el('details');box.append(el('summary',label+' ('+rows.length+')'));
  if(!rows.length)box.append(el('p','Нет.'));
  else{
    const list=el('ul');let visible=30;let query='';
    const input=el('input');input.type='search';input.placeholder='Найти по ID, группе или навыку';input.setAttribute('aria-label',label+': поиск');
    const more=el('button','Показать ещё','button outline');more.type='button';
    const show=()=>{list.replaceChildren();const match=rows.filter(r=>(r.id+' '+r.group+' '+r.skills.join(' ')).toLowerCase().includes(query));
      for(const row of match.slice(0,visible))list.append(el('li',row.id+' · '+row.group+' · '+row.skills.join(', ')));
      if(!match.length)list.append(el('li','Ничего не найдено.'));
      more.hidden=match.length<=visible;
    };
    input.addEventListener('input',()=>{query=input.value.trim().toLowerCase();visible=30;show();});
    more.addEventListener('click',()=>{visible+=30;show();});
    show();box.append(input,list,more);
  }
  return box;
}
function proof(title,p){
  const x=el('article',undefined,'panel');x.append(el('h3',title));
  if(!p.total){x.append(el('p',p.locked?'Проверка скрыта. Сначала зафиксируй лучший вариант подбора в карточке решения.':'Проверочной подборки нет. Это результат только на данных подбора.'));return x;}
  x.append(el('p','Совпадения: '+p.before+' → '+p.after+' из '+p.total+' · '+pp(p.before,p.after,p.total)));
  const chart=el('div',undefined,'chart');chart.setAttribute('aria-hidden','true');
  for(const [name,value,klass] of [['Было',p.before,'before'],['Стало',p.after,'after']]){
    const row=el('div',undefined,'chart-row '+klass);
    const track=el('div',undefined,'chart-track'),fill=el('div',undefined,'chart-value');
    const pct=value*100/p.total;fill.style.width=pct+'%';track.append(fill);
    row.append(el('span',name),track,el('span',pct.toFixed(1)+'%'));chart.append(row);
  }
  x.append(chart);
  const sc=el('div',undefined,'table-scroll');const t=el('table');const head=el('thead'),body=el('tbody'),row=el('tr');
  for(const z of ['Группа','Было','Стало','Всего']){const c=el('th',z);c.scope='col';row.append(c);}
  head.append(row);
  p.groups.forEach(g=>{const r=el('tr');for(const v of [g.name,g.before,g.after,g.total])r.append(el('td',v));body.append(r);});
  t.append(head,body);sc.append(t);
  x.append(sc,evidenceRows('Добавились',p.gain),evidenceRows('Потерялись',p.loss));
  return x;
}
function render(){
  const r=result,v=r.options[selected];
  by('export').disabled=!r;
  const text=!r.feasible?'Нет плана, который влезает в лимит и соблюдает все зависимости.':
    !r.viable?'Ограничение по группам исключило все варианты. Попробуй поднять лимит или снять защиту групп.':
    r.recommendation===null?'По критерию подбора убедительной причины менять текущий план нет.':
    r.currentHours>r.budget?'Текущая программа превышает лимит. Ниже варианты, которые в него укладываются.':
    'Есть вариант с большим числом совпадений на подборе. Проверь потери и результат на отдельной выборке.';
  by('headline').textContent=text;
  by('metrics').replaceChildren(
    metric('Часы',v?r.currentHours+' → '+v.hours:String(r.currentHours),'лимит '+r.budget+' ч'),
    metric('На подборе',pair(v?v.fit:r.baseScore,r.training),'было '+pair(r.baseScore,r.training)),
    metric('На проверке',canSeeCheck(r,v)?pair(v?v.checkProof.after:r.baselineHeld,r.holdout):'Закрыто',canSeeCheck(r,v)?'было '+pair(r.baselineHeld,r.holdout):r.holdout+' строк отложено')
  );
  by('options').replaceChildren();
  r.options.forEach((v,i)=>{
    const b=el('button',i===0&&r.recommendation!==null?'Лучший по подбору':'Вариант '+(i+1), 'button outline');
    b.type='button';b.setAttribute('aria-pressed',String(i===selected));
    b.addEventListener('click',()=>{selected=i;render();by('options').children[i].focus();});
    by('options').append(b);
  });
  const resultBox=by('details');resultBox.replaceChildren();
  if(v){
    const changes=el('div',undefined,'changes');
    changes.append(column('Добавить',v.add),column('Убрать',v.remove));
    const proofs=el('div',undefined,'proof-grid');proofs.append(proof('Подбор · fit',v.fitProof),proof('Проверка · check',canSeeCheck(r,v)?v.checkProof:{total:0,locked:Boolean(r.holdout)}));
    const sequence=el('details',undefined,'panel');sequence.append(el('summary','Допустимый порядок модулей'));
    const ol=el('ol');for(const m of v.order)ol.append(el('li',m.name+' · '+m.hours+' ч'));sequence.append(ol);
    resultBox.append(changes,proofs,sequence);
    if(canSeeCheck(r,v)&&v.checkProof.total&&v.checkProof.after<v.checkProof.before)
      resultBox.append(el('p','На проверочной выборке стало хуже. Это повод не принимать замену без дополнительной проверки.','error'));
  }
  if(r.training<30||r.holdout<30)resultBox.append(el('p','Подбор или проверка меньше 30 вакансий. Считай результат разведочным: это порог внимания, не статистический тест.','small'));
  window.dispatchEvent(new Event('recut:render'));
  resultBox.append(el('p','Допустимых планов: '+r.feasible+'; после ограничения по группам: '+r.viable+'. Схлопнуто дубликатов: '+r.duplicates+'. Вакансий с навыком, которого нет ни в одном варианте программы: '+r.unknown.fit+' на подборе, '+r.unknown.check+' на проверке. Они остаются в знаменателе.','small'));
}
function report(){
  const r=result;if(!r)return;const originalOption=r.options[selected],v=originalOption&&publicOption(r,originalOption);
  const out=['Срез / Skill Decay Monitor','Источник: '+(isDemo?'содержит вымышленные данные. Не использовать как оценку рынка.':'загруженные пользователем требования; источник и самостоятельность выборок не проверены приложением.'),
    'Примечание об источнике: '+(by('origin').value.trim()||'не указано'),
    'Лимит часов: '+r.budget+'; было '+r.currentHours,
    'Защита групп на fit: '+(r.guard?'да':'нет'),
    'Допустимых планов: '+r.feasible+'; после защиты: '+r.viable,
    'Дубликатов схлопнуто: '+r.duplicates,by('headline').textContent,''];
  if(v){
    out.push('Вариант '+(selected+1)+' · '+v.hours+' ч');
    for(const [label,mods] of [['Добавить',v.add],['Убрать',v.remove],['Порядок',v.order]])
      out.push(label+': '+(mods.map(m=>m.name+' ('+m.hours+' ч)').join('; ')||'—'));
    for(const [label,p] of [['Подбор',v.fitProof],['Проверка',v.checkProof]]){
      if(label==='Проверка'&&!canSeeCheck(r,originalOption)){out.push('',label+': результат не открыт.');continue;}
      out.push('',label+': '+p.before+' → '+p.after+' из '+p.total+' '+pp(p.before,p.after,p.total));
      for(const g of p.groups)out.push('  '+g.name+': '+g.before+' → '+g.after+' из '+g.total);
      for(const [prefix,list] of [['+',p.gain],['−',p.loss]])for(const job of list)
        out.push(prefix+' '+job.id+' | '+job.group+' | '+job.skills.join(', '));
    }
  }else out.push('Текущий план: '+pair(r.baseScore,r.training)+' на подборе.');
  out.push('','Совпадение означает только, что все отмеченные обязательные навыки встречаются в плане. Это не прогноз найма.');
  const url=URL.createObjectURL(new Blob([out.join('\n')],{type:'text/plain;charset=utf-8'}));
  const a=el('a');a.href=url;a.download='srez-report.txt';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
}
function reset(){
  by('planRaw').value=original.plan;by('jobRaw').value=original.jobs;by('budget').value=40;by('guard').checked=false;by('origin').value='';by('aliases').value='';by('projectName').value='Пилот · аналитика данных';
  for(const id of ['planFile','jobFile'])by(id).value='';
  run();
}
for(const [input,target] of [['planFile','planRaw'],['jobFile','jobRaw']]){
  by(input).addEventListener('change',async ev=>{
    const f=ev.target.files[0];if(!f)return;
    try{
      if(f.size>1500000)throw new Error('Файл больше 1,5 МБ.');
      const bytes=await f.arrayBuffer();
      const decode=()=>{try{return new TextDecoder('utf-8',{fatal:true}).decode(bytes);}catch{throw new Error('Сохрани CSV в кодировке UTF-8.');}};
      by(target).value=decode();stale();
    }catch(e){by('error').textContent=e.message;by('error').hidden=false;by(input).value='';}
  });
}
by('inputs').addEventListener('submit',ev=>{ev.preventDefault();run();});
for(const id of ['budget','guard','planRaw','jobRaw','aliases'])by(id).addEventListener('input',stale);
by('reset').addEventListener('click',reset);by('export').addEventListener('click',report);
reset();
