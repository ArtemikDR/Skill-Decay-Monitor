'use strict';
const W=RecutWorkspace;
const PROJECT='sdm-recut-project-v1',JOURNAL='sdm-recut-journal-v1';
const csvHeader='id;name;hours;status;teaches;requires';
let journal=[];
const maxJournal=12;
function status(s){by('studioStatus').textContent=s;}
function file(name,text,type='text/plain;charset=utf-8'){
  const url=URL.createObjectURL(new Blob([text],{type}));
  const a=el('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
function getProject(){
 return W.project({v:1,name:by('projectName').value,plan:by('planRaw').value,jobs:by('jobRaw').value,origin:by('origin').value,
  alias:by('aliases').value,budget:Number(by('budget').value),guard:by('guard').checked});
}
function applyProject(raw){
 const p=W.project(raw);
 by('projectName').value=p.name;by('planRaw').value=p.plan;by('jobRaw').value=p.jobs;by('origin').value=p.origin;
 by('aliases').value=p.alias;by('budget').value=p.budget;by('guard').checked=p.guard;
 for(const id of ['planFile','jobFile'])by(id).value='';
 run();
}
function guardAction(fn){return async ev=>{try{await fn(ev);}catch(e){status(e.message||'Не удалось выполнить действие.');}};}
function on(id,fn){by(id).addEventListener('click',guardAction(fn));}
function table(container,heads,rows){
 const wrap=el('div',undefined,'table-scroll');const t=el('table');const h=el('thead');const tr=el('tr');
 for(const v of heads){const th=el('th',v);th.scope='col';tr.append(th);}h.append(tr);
 const b=el('tbody');for(const r of rows){
   const tr=el('tr');for(const v of r){const d=el('td');if(v instanceof Node)d.append(v);else d.textContent=v;tr.append(d);}b.append(tr);
 }
 t.append(h,b);wrap.append(t);container.append(wrap);
}
on('saveProject',()=>{localStorage.setItem(PROJECT,JSON.stringify(getProject()));status('Черновик сохранён только в этом браузере.');});
on('loadProject',()=>{const p=localStorage.getItem(PROJECT);if(!p)throw Error('Нет сохранённого черновика.');applyProject(JSON.parse(p));status('Сохранённый проект открыт.');});
on('exportProject',()=>file('srez-project.json',JSON.stringify(getProject(),null,2),'application/json'));
by('importProject').addEventListener('change',guardAction(async ev=>{
 const f=ev.target.files[0];ev.target.value='';if(!f)return;
 if(f.size>4000000)throw Error('JSON проекта больше 4 МБ.');
 applyProject(JSON.parse(await f.text()));status('Проект импортирован.');
}));
on('downloadPlan',()=>file('srez-plan.csv','\uFEFF'+W.planCsv(Recut.readPlan(by('planRaw').value),true),'text/csv;charset=utf-8'));
on('downloadJobs',()=>file('srez-jobs.csv','\uFEFF'+W.jobsCsv(Recut.readJobs(by('jobRaw').value).rows,true),'text/csv;charset=utf-8'));
on('dataHealth',()=>{
 const map=W.aliases(by('aliases').value);
 const jobs=map.jobs(Recut.readJobs(by('jobRaw').value)),plan=map.plan(Recut.readPlan(by('planRaw').value));
 const fit=jobs.rows.filter(j=>j.cohort==='fit').length;const q=W.quality(plan,jobs);
 const box=by('auditContent');box.replaceChildren(el('p','Уникальных вакансий: '+jobs.rows.length+' · подбор '+fit+' · проверка '+(jobs.rows.length-fit)+' · дубликатов '+jobs.duplicates+'.'));
 box.append(el('p','Разных наборов в подборе: '+q.fitBundles+', в проверке: '+q.checkBundles+'. Совпадающие шаблоны группы и навыков: '+q.sharedBundles+'. Это не признак утечки само по себе.'));
 box.append(el('p','Разных навыков, которым учат модули: '+q.known+' · правил словаря '+map.count+'.'));
 if(q.unknown.length)table(box,['Навык вне плана','Строк вакансий'],q.unknown.slice(0,25));
 else box.append(el('p','В требованиях нет навыков вне вариантов плана.'));
 by('auditBox').hidden=false;by('auditBox').open=true;status('Проверка данных открыта под настройками.');
});
on('checkBudgets',()=>{
 if(!result||!activeInputs)throw Error('Сначала сравни планы.');
 const pass=[-8,-4,0,4,8].map(n=>n+result.budget).filter(n=>n>=1&&n<=2000);
 const box=by('budgetContent');box.replaceChildren(el('p','Проверочная выборка не влияет на отбор ни при одном лимите. Не выбирай бюджет по результату check, если хочешь сохранить независимую проверку.'));
 const rows=pass.map(budget=>{
   const r=Recut.solve(activeInputs.plan,activeInputs.jobs,{budget,guard:result.guard});
   const v=r.options[0];
   const keep=r.currentHours<=budget&&r.recommendation===null;
   const label=keep?'Текущая программа':v?.add.map(m=>m.name).join(', ')||(v?'Без новых модулей':'Нет варианта');
   const btn=el('button','Применить','button outline');btn.type='button';
   btn.addEventListener('click',()=>{by('budget').value=budget;run();});
   if(budget===result.budget)btn.disabled=true;
   return [budget,label,keep?pair(r.baseScore,r.training):v?pair(v.fit,r.training):'—',isDemo?(keep?pair(r.baselineHeld,r.holdout):v?pair(v.checkProof.after,r.holdout):'—'):'закрыто',btn];
 });
 table(box,['Лимит, ч','Что добавить','Подбор','Проверка',''],rows);by('budgetBox').hidden=false;by('budgetBox').open=true;
});
on('exportEvidence',()=>{const v=result?.options[selected];if(!v)throw Error('Сначала выбери вариант.');file('srez-izmeneniya.csv','\uFEFF'+W.evidenceCsv(publicOption(result,v)),'text/csv;charset=utf-8');});
function brief(){
 const v=result?.options[selected];if(!v)throw Error('Сначала выбери вариант.');
 return ['Срез / '+by('projectName').value,(isDemo?'Демонстрационные данные.':'Данные пользователя.'),'Часы: '+result.currentHours+' → '+v.hours,
  'Подбор: '+v.fitProof.before+' → '+v.fitProof.after+' из '+v.fitProof.total,
  canSeeCheck(result,v)&&v.checkProof.total?'Проверка: '+v.checkProof.before+' → '+v.checkProof.after+' из '+v.checkProof.total:'Проверка отсутствует или скрыта.',
  'Добавить: '+(v.add.map(m=>m.name).join('; ')||'—'),'Убрать: '+(v.remove.map(m=>m.name).join('; ')||'—')].join('\n');
}
on('copyDecision',async()=>{
 const txt=brief();
 try{await navigator.clipboard.writeText(txt);status('Сводка скопирована.');}
 catch{file('srez-svodka.txt',txt);status('Доступ к буферу обмена недоступен. Сводка скачана файлом.');}
});
function saveJournal(){try{localStorage.setItem(JOURNAL,JSON.stringify(journal));return true;}catch{return false;}}
function renderJournal(){
 const l=by('journalList');l.replaceChildren();by('exportJournal').disabled=!journal.length;
 if(!journal.length){l.append(el('p','Пока нет сохранённых решений. Закрепи вариант из результатов.','empty'));return;}
 journal.forEach((s,i)=>{
  const panel=el('article',undefined,'panel');panel.append(el('h3',s.title));
  panel.append(el('p',[s.isDemo?'Демо':'Свои данные',s.hours+' ч из '+s.budget,s.guard?'с защитой групп':'без защиты групп'].join(' · ')));
  if(s.origin)panel.append(el('p',s.origin,'fineprint'));
  panel.append(el('p','Подбор: '+s.fit.before+' → '+s.fit.after+' из '+s.fit.total));
  panel.append(el('p',s.check.total?'Проверка: '+s.check.before+' → '+s.check.after+' из '+s.check.total+' · потерь '+s.check.loss:'Проверка отсутствует'));
  panel.append(el('p','Добавить: '+(s.changes.add.join(', ')||'—')+' · убрать: '+(s.changes.remove.join(', ')||'—')));
  const btn=el('button','Убрать из журнала','button outline');btn.type='button';btn.addEventListener('click',()=>{journal.splice(i,1);saveJournal();renderJournal();});panel.append(btn);l.append(panel);
 });
}
try{
 const x=JSON.parse(localStorage.getItem(JOURNAL)||'[]');
 if(Array.isArray(x))journal=x.slice(0,maxJournal).filter(s=>s&&typeof s.title==='string'&&s.fit&&s.check&&Array.isArray(s.changes?.add)&&Array.isArray(s.changes?.remove));
}catch{}
on('pinDecision',()=>{
 const v=result?.options[selected];if(!v)throw Error('Сначала выбери вариант.');
 if(journal.length>=maxJournal)throw Error('В журнале максимум 12 карточек. Удали одну или выгрузи журнал.');
 const s=W.scenario(by('projectName').value,by('origin').value,result,publicOption(result,v),isDemo);
 if(journal.some(x=>JSON.stringify(x)===JSON.stringify(s)))throw Error('Такой вариант уже есть в журнале.');
 journal.push(s);const persisted=saveJournal();renderJournal();status(persisted?'Вариант сохранён в журнале.':'Вариант добавлен на время сессии. Память браузера недоступна.');
 by('journal').scrollIntoView();
});
on('exportJournal',()=>file('srez-resheniya.json',JSON.stringify(journal,null,2),'application/json'));
const ids=['moduleId','moduleName','moduleHours','moduleState','moduleTeaches','moduleRequires'];
let editId='';
function moduleStatus(s){by('moduleStatus').textContent=s;}
function planForEdit(){const text=by('planRaw').value.trim();return text&&text!==csvHeader?Recut.readPlan(text):[];}
function edit(m){
 editId=m?.id||'';
 const fields=[editId,m?.name||'',m?.hours||8,m?.status||'candidate',m?.teaches.join('|')||'',m?.requires.join('|')||''];
 ids.forEach((id,i)=>by(id).value=fields[i]);by('moduleId').readOnly=!!m;by('removeModule').disabled=!m;
}
function listModules(){
 const x=by('moduleList');x.replaceChildren();
 for(const m of planForEdit()){
  const b=el('button',m.name+' · '+m.hours+' ч','button outline');b.type='button';b.addEventListener('click',()=>{moduleStatus('');edit(m);});x.append(b);
 }
}
on('editModules',()=>{moduleStatus('');listModules();edit(null);by('moduleDialog').showModal();});
on('closeModules',()=>by('moduleDialog').close());
on('newModule',()=>{edit(null);moduleStatus('');by('moduleId').focus();});
function setPlan(plan){
 const csv=W.planCsv(plan);
 if(plan.length)Recut.readPlan(csv);
 by('planRaw').value=csv;stale();listModules();
}
by('moduleForm').addEventListener('submit',ev=>{
 ev.preventDefault();
 try{
  const [id,name,hours,status,teaches,requires]=ids.map(id=>by(id).value);
  const p=planForEdit();if(!editId&&p.some(m=>m.id===id))throw Error('Этот ID уже занят.');
  setPlan(W.patch(p,{id,name,hours:Number(hours),status,teaches,requires}));
  edit(planForEdit().find(m=>m.id===id));moduleStatus('Модуль сохранён. Закрой редактор и пересчитай.');
 }catch(e){moduleStatus(e.message);}
});
on('removeModule',()=>{
 if(!editId)return;const m=planForEdit().find(m=>m.id===editId);
 if(m?.status==='fixed'){moduleStatus('Обязательный модуль нельзя удалить, пока он отмечен обязательным.');return;}
 setPlan(planForEdit().filter(m=>m.id!==editId));edit(null);moduleStatus('Модуль удалён из текущего черновика.');
});
function resultActions(){
 for(const id of ['exportEvidence','copyDecision','pinDecision'])by(id).disabled=!result?.options[selected];
 by('checkBudgets').disabled=!result;
 by('auditBox').hidden=true;
}
window.addEventListener('recut:clear',resultActions);window.addEventListener('recut:render',resultActions);
resultActions();renderJournal();
