'use strict';
const labels={demo:'Демо · не решение',pilot:'Можно обсуждать пилот',hold:'Пока не менять курс',regress:'На проверке стало хуже',explore:'Только разведочный анализ',pending:'Проверка закрыта',empty:'Нет варианта для оценки'};
function conditions(){
 const int=(id,min,max)=>Math.min(max,Math.max(min,Number(by(id).value)||min));
 return {minN:int('minimumRows',10,1500),minGain:int('minimumGain',0,100),groupMax:int('maxLoss',0,100),independent:by('independent').checked};
}
function activeReview(){
 const r=result,v=r?.options[selected];
 if(!v)return {code:'empty',flags:[]};
 if(isDemo)return RecutRelease.verdict(v.checkProof,{demo:true,...conditions()});
 const a=reviewRecord();if(primaryReviewed(r,v))return RecutRelease.verdict(v.checkProof,a.rules);
 if(selected!==0||a)return {code:'explore',flags:[selected!==0?'Проверяется только первый вариант, выбранный по данным fit. Его альтернативы можно сравнить на fit.':'В этой вкладке эту выборку уже открывали для другого набора условий. Нужна другая выборка.']};
 return {code:'pending',flags:['Результат check не показывается до фиксации варианта. Сначала задай пороги ниже.']};
}
function updateReview(){
 const r=result,v=r?.options[selected],state=activeReview(),record=reviewRecord();
 by('reviewBadge').textContent=labels[state.code];by('reviewBadge').dataset.kind=state.code;
 const memo={demo:'Пример демонстрирует цену замены, а не спрос на рынке.',pilot:'Условия пройдены в этой выборке. Проведи ограниченный пилот, не меняй весь курс автоматически.',hold:'Предварительное решение должно выдержать критерии ниже.',regress:'В отложенной подборке совпадений меньше, чем у текущего курса.',pending:'Подбор сделан по fit. Зафиксируй его перед просмотром проверки.',explore:'Не используй это как независимое подтверждение.',empty:'Сначала сравни планы и выбери вариант.'};
 by('reviewText').textContent=memo[state.code]+(state.pValue===null||state.pValue===undefined?'':' Парный тест: p '+(state.pValue<.001?'< 0,001':'= '+state.pValue.toFixed(3).replace('.',','))+'.');
 by('reviewFlags').replaceChildren(...state.flags.map(t=>el('li',t)));
 by('revealHoldout').hidden=isDemo||state.code!=='pending'||!r?.holdout;
 by('downloadDecision').disabled=!v;
 for(const id of ['minimumRows','minimumGain','maxLoss','independent'])by(id).disabled=!!record;
 if(record&&primaryReviewed(r,v)){
  by('minimumRows').value=record.rules.minN;by('minimumGain').value=record.rules.minGain;
  by('maxLoss').value=record.rules.groupMax;by('independent').checked=record.rules.independent;
 }
}
on('revealHoldout',()=>{
 if(!rawReviewKeys||!result?.holdout||selected!==0||isDemo||reviewRecord())return;
 // No claim of durable blind testing: users can read their own files or open a fresh session.
 openedReviews.set(rawReviewKeys.cohort,{candidate:rawReviewKeys.candidate,rules:conditions()});render();
});
on('downloadDecision',()=>{
 const r=result,v=r?.options[selected];if(!v)return;
 const s=activeReview(),released=canSeeCheck(r,v),rules=reviewRecord()?.rules||conditions();
 const f=[by('projectName').value,'Источник: '+(by('origin').value||'не указан'),'Решение: '+labels[s.code],
 'Было '+r.currentHours+' ч, после '+v.hours+' ч, лимит '+r.budget+' ч',
 'Добавить: '+(v.add.map(x=>x.name).join(', ')||'—'),'Убрать: '+(v.remove.map(x=>x.name).join(', ')||'—'),
 'Подбор: '+v.fitProof.before+' → '+v.fitProof.after+' из '+v.fitProof.total,
 released?'Проверка: '+v.checkProof.before+' → '+v.checkProof.after+' из '+v.checkProof.total:'Проверка не была открыта для варианта.',
 'Заданные критерии: минимум '+rules.minN+' строк, прирост от '+rules.minGain+' п. п., падение групп до '+rules.groupMax+' п. п.',
 ...s.flags,'Парный тест применим при независимости строк; это не вероятность найма. Фиксация работает только в текущей вкладке.'];
 file('srez-kartochka-resheniya.txt',f.join('\n'));
});
function showCourses(){
 const input=by('advisorSkills').value;
 const found=RecutCatalog.recommend(input,RecutAdvisorModel),out=by('courseResults');
 out.replaceChildren();
 for(const x of found.list){
  const a=el('article',undefined,'course-card');
  a.append(el('p',x.provider+' · '+x.lang+' · '+x.kind,'course-meta'),el('h3',x.title),el('p',x.why));
  const link=el('a','Открыть у провайдера');link.href=x.url;link.target='_blank';link.rel='noopener noreferrer';a.append(link);out.append(a);
 }
 const matched=found.resolved.filter(x=>x.neural).map(x=>'«'+x.input+'» → '+x.label);
 const messages=[];
 if(matched.length)messages.push('Нейросеть предложила: '+matched.join('; ')+'. Проверь интерпретацию.');
 if(found.unknown.length)messages.push('Каталог не знает: '+found.unknown.map(v=>'«'+v+'»').join(', ')+'.');
 if(!found.list.length&&!found.unknown.length)messages.push('Напиши цель или введи SQL, Python, pandas, Power BI, статистика, Git или визуализация.');
 by('advisorStatus').textContent=messages.join(' ');
 return found;
}
on('advisorSearch',showCourses);
by('advisorSkills').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();showCourses();}});
on('advisorFromPlan',()=>{
 const v=result?.options[selected];if(!v)throw Error('Сначала выбери вариант программы.');
 const removed=new Set(v.remove.flatMap(x=>x.teaches));const add=[...new Set(v.add.flatMap(x=>x.teaches))].filter(x=>!removed.has(x));
 by('advisorSkills').value=(add.length?add:[...new Set(v.add.flatMap(x=>x.teaches))]).join(' | ').slice(0,160);
 showCourses();
});
for(const event of ['recut:clear','recut:render'])window.addEventListener(event,updateReview);
for(const id of ['minimumRows','minimumGain','maxLoss','independent'])by(id).addEventListener('input',updateReview);
updateReview();
