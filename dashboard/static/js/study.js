function studyExperience(v){
  return String(v['Опыт']||'Не указан').trim()||'Не указан';
}

function skillGaps(rows, known, experience='') {
  const counts=new Map(), gaps=new Map(), covered=[], pairs=new Map(), missingBySkill=new Map();
  let total=0, selected=0;
  rows.forEach((v,i)=>{
    if(experience && studyExperience(v)!==experience)return;
    selected++;
    const skills=[...new Set((Array.isArray(v.technologies)?v.technologies:[]).filter(s=>typeof s==='string' && s.trim()))];
    if(!skills.length)return;
    total++;
    for(const s of skills) counts.set(s,(counts.get(s)||0)+1);
    const missing=skills.filter(s=>!known.has(s));
    if(!missing.length) covered.push(i);
    if(missing.length===1){
      const s=missing[0];
      if(!gaps.has(s))gaps.set(s,[]);
      gaps.get(s).push(i);
    }
    if(missing.length===2){
      const key=JSON.stringify(missing.sort());
      if(!pairs.has(key))pairs.set(key,[]);
      pairs.get(key).push(i);
    }
    for(const s of missing){
      if(!missingBySkill.has(s))missingBySkill.set(s,[]);
      missingBySkill.get(s).push(i);
    }
  });
  return {counts,gaps,covered,total,selected,pairs,missingBySkill};
}

// Строки с одним и двумя пробелами не пересекаются. Проверяем только пары,
// которые встречаются в объявлениях, и два лучших одиночных варианта.
function studyChoices(data){
  const single=s=>data.gaps.get(s)?.length||0;
  const order=(a,b)=>single(b)-single(a)||data.counts.get(b)-data.counts.get(a)||a.localeCompare(b,'ru');
  const skills=[...data.missingBySkill.keys()].sort(order);
  let best=skills.slice(0,2), gain=best.reduce((n,s)=>n+single(s),0);
  for(const [key,ids] of data.pairs){
    const pair=JSON.parse(key);
    const n=ids.length+single(pair[0])+single(pair[1]);
    if(n>gain){best=pair.sort(order);gain=n;}
  }
  return {skills,best,gain};
}

function studyScenario(data,a,b){
  const first=data.gaps.get(a)||[],second=a===b?[]:data.gaps.get(b)||[];
  const both=data.pairs.get(JSON.stringify([a,b].sort()))||[];
  return {first,second,both,added:[...first,...second,...both]};
}

function renderStudy(rows,openVacancy,context={}){
  const root=byId('study');
  root.replaceChildren();
  root.hidden=false;
  root.tabIndex=-1;
  if(!rows.length){
    root.append(el('p','Вакансий не найдено. Попробуйте более общее название или другой регион.'));
    return;
  }
  const key='sdm.skills.v1';
  let known=new Set();
  try{
    const list=JSON.parse(localStorage.getItem(key));
    if(Array.isArray(list))known=new Set(list.filter(v=>typeof v==='string'));
  }catch{}
  const tags=el('div'),result=el('div'),reset=el('button','Снять отметки в этой выборке'),notice=el('p');
  const intro=el('div'),levels=el('select'),levelLabel=el('label','Требуемый опыт'),coverage=el('p');
  const frequencies=new Map();
  for(const row of rows){
    const level=studyExperience(row);
    frequencies.set(level,(frequencies.get(level)||0)+1);
  }
  levels.add(new Option('Любой опыт · '+rows.length,''));
  for(const [s,n] of frequencies)levels.add(new Option(s+' · '+n,s));
  const planned=context.planned;
  if(planned?.experience && frequencies.has(planned.experience))levels.value=planned.experience;
  levelLabel.append(levels);
  tags.className='study-tags';
  result.className='study-result';
  notice.setAttribute('role','status');
  reset.type='button';
  intro.append(el('small','ВАШИ НАВЫКИ'),el('h2','Что изучить дальше?'),levelLabel,coverage,
    el('p','Отметьте знакомые технологии. Число рядом показывает, в скольких вакансиях встречается навык.'),tags,reset,notice);
  root.append(intro,result);
  const buttons=new Map();
  function filter(){
    const initial=skillGaps(rows,known,levels.value);
    coverage.textContent='Технологии найдены в '+initial.total+' из '+initial.selected+' объявлений. Фильтр опыта действует только на этот раздел.';
    tags.replaceChildren();buttons.clear();
    notice.textContent='';
    for(const [s,n] of [...initial.counts].sort((a,b)=>b[1]-a[1])){
      const b=el('button',s+' · '+n);b.type='button';
      b.onclick=()=>{if(known.has(s))known.delete(s);else known.add(s);update(true);};
      tags.append(b);buttons.set(s,b);
    }
    reset.onclick=()=>{for(const s of initial.counts.keys())known.delete(s);update(true);};
    update(false);
  }
  function update(save){
    if(save)try{localStorage.setItem(key,JSON.stringify([...known]));notice.textContent='Отметки сохранены в этом браузере.';}catch{notice.textContent='Браузер не сохранил отметки.';}
    for(const [s,b] of buttons)b.setAttribute('aria-pressed',String(known.has(s)));
    const data=skillGaps(rows,known,levels.value);
    const {covered,total}=data;
    reset.disabled=![...buttons.keys()].some(s=>known.has(s));
    result.replaceChildren(el('small','СИМУЛЯТОР НАВЫКОВ'));
    if(!total){
      result.append(el('p','В этой выборке не удалось распознать технологии. Прочитайте требования в досье вакансий ниже.'));
      return;
    }
    const {skills,best,gain}=studyChoices(data);
    function examples(parent,title,ids){
      if(!ids.length)return;
      const box=el('details');box.append(el('summary',title+' · '+ids.length));
      let cursor=0;
      const more=el('button','Ещё примеры');more.type='button';
      function page(){
        more.remove();
        const start=cursor;
        for(;cursor<Math.min(start+8,ids.length);cursor++){
          const i=ids[cursor];
          const btn=el('button',[rows[i]['Должность']||'Вакансия',rows[i]['Компания'],rows[i]['Город']].filter(Boolean).join(' · '));
          btn.type='button';btn.onclick=()=>{openVacancy(i);const panel=byId('vac-dossier');panel.tabIndex=-1;panel.focus({preventScroll:true});panel.scrollIntoView({block:'center'});};
          box.append(btn);
          if(cursor===start && start>0)btn.focus();
        }
        if(cursor<ids.length)box.append(more);
      }
      more.onclick=page;box.ontoggle=()=>{if(box.open && !cursor)page();};parent.append(box);
    }
    if(!skills.length){
      result.append(el('h3','Все найденные навыки отмечены'),el('p','Проверьте опыт и остальные условия в объявлениях.'));
      examples(result,'Открыть досье',covered);
      return;
    }
    result.append(el('h3',best.length===2?'Какой навык даст больше совпадений?':'Что изменится с новым навыком?'));
    const controls=el('div'),chart=el('div'),proof=el('div');
    controls.className='study-selects';chart.className='study-chart';chart.setAttribute('aria-live','polite');
    const selects=best.map((s,i)=>{
      const label=el('label',i?'Второй навык':'Первый навык'),select=el('select');
      for(const skill of skills)select.add(new Option(skill,skill));
      select.value=s;label.append(select);controls.append(label);return select;
    });
    result.append(controls,chart,el('p','Совпадение означает, что отмечены все распознанные технологии в объявлении. Опыт и обязательность требований проверьте отдельно.'),proof);
    let previous=best;
    function compare(changed){
      if(selects.length===2 && selects[0].value===selects[1].value)selects[1-changed].value=previous[changed];
      previous=selects.map(s=>s.value);
      const [a,b]=previous,scenario=studyScenario(data,a,b);
      const {first,second,both,added}=scenario;
      chart.replaceChildren();proof.replaceChildren();
      function bar(name,extra){
        const row=el('div'),track=el('div'),base=el('i'),plus=el('i');
        row.className='study-bar';
        base.style.width=100*covered.length/total+'%';
        plus.style.width=100*extra/total+'%';
        track.append(base,plus);track.setAttribute('aria-hidden','true');
        row.append(el('span',name),el('b',(covered.length+extra)+' из '+total+(extra?' (+'+extra+')':'')),track);
        chart.append(row);
      }
      bar('Сейчас',0);bar(a,first.length);
      if(b){bar(b,second.length);bar('Оба навыка',added.length);}
      if(both.length)chart.append(el('p','Объявлений, где нужны оба навыка для полного совпадения по тегам: '+both.length+'.'));
      if(!added.length)chart.append(el('p',gain?'Эта комбинация не добавит полных совпадений. Попробуйте другую.':'Даже с двумя новыми навыками останутся пробелы. Начните с частого требования и проверьте его на примерах.'));
      if(b && added.length<gain){
        const restore=el('button','Показать пару с наибольшим приростом (+'+gain+')');
        restore.type='button';restore.onclick=()=>{selects.forEach((s,i)=>s.value=best[i]);compare();selects[0].focus();};
        proof.append(restore);
      }
      for(const s of previous){
        const group=el('div'),plan=el('button','Задача на неделю · '+s);
        group.className='study-evidence';plan.className='study-plan';plan.type='button';
        plan.onclick=()=>weeklyPlan.start({skill:s,experience:levels.value,query:context.query,area:context.searchArea});
        const solo=data.gaps.get(s)||[];
        examples(group,'Не хватает только '+s,solo);
        if(data.counts.get(s)>solo.length)examples(group,'Все упоминания · '+s,data.missingBySkill.get(s));
        group.append(plan);proof.append(group);
      }
      examples(proof,'Не хватает именно этой пары',both);
      examples(proof,'Уже совпадают по технологиям',covered);
    }
    selects.forEach((select,i)=>select.onchange=()=>compare(i));
    compare();
  }
  levels.onchange=filter;filter();
  if(planned?.skill){
    const current=skillGaps(rows,known,levels.value);
    notice.textContent=planned.experience && !levels.value?
      'Прежний уровень опыта не встретился. Показаны все вакансии.':
      'Навык из плана «'+planned.skill+'» упомянут в '+(current.counts.get(planned.skill)||0)+' из '+current.selected+' объявлений.';
  }
}
if(typeof module!=='undefined')module.exports=Object.assign(skillGaps,{studyChoices,studyScenario});
