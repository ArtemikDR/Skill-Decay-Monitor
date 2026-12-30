let vacancyMapResize;
const compact = value => value == null ? 'Нет данных' : Number(value.toFixed(2)).toLocaleString('ru-RU');
const outlookLabels={DECLINING:'Снижение', STABLE:'Стабильность', RISING:'Рост'};
const trendAdvice={DECLINING:'Сверьте этот сигнал с требованиями интересующих вас вакансий.', STABLE:'Поддерживайте этот навык в рабочем состоянии.', RISING:'Присмотритесь к технологиям с прогнозом роста.'};
function unconfirmed(t){
  return t.forecast==='DECLINING' && t.decline_alert!==true;
}
function direction(t){
  if(unconfirmed(t))return 'Недостаточно подтверждений';
  return t.decline_alert?'Возможен спад':outlookLabels[t.forecast]||'Нет данных';
}
function guidance(t){
  if(unconfirmed(t))return 'Сигналы расходятся или не хватает истории. Проверьте текущие вакансии.';
  return trendAdvice[t.forecast];
}
function trendTechnologies(profile){
  return profile.technologies.filter(t=>t.valid && outlookLabels[t.forecast]);
}
function renderOutlook(profile,total){
  const block=el('section');
  block.className='technology-outlook';
  block.setAttribute('aria-label','Прогноз использования технологий');
  block.append(el('h3','Что делать дальше'),el('p','Прогноз популярности технологий на '+profile.forecast_year+' год по мировым опросам, не по числу вакансий.'));
  const all=trendTechnologies(profile);
  for(const [name,title,advice] of [
    ['DECLINING','Возможный спад','В скобках указано число вакансий с навыком. Снижение популярности не означает потерю работы.'],
    ['RISING','Присмотреться','Рассмотрите эти технологии для дальнейшего обучения.'],
    ['STABLE','Поддерживать','Навыки с относительно стабильной популярностью.']
  ]){
    const declining=name==='DECLINING';
    const group=all.filter(t=>t.forecast===name).sort((a,b)=>Number(unconfirmed(a))-Number(unconfirmed(b))||b.count-a.count||a.name.localeCompare(b.name));
    const visible=group.filter(t=>!unconfirmed(t));
    const line=el('div');line.className='outlook-row';line.dataset.trend=name.toLowerCase();
    const heading=el('div');heading.className='outlook-heading';
    heading.append(el('b',title),el('span',(declining?'Предупреждения':outlookLabels[name])+' ('+visible.length+')'));
    const content=el('div');content.className='outlook-content';
    if(group.length){
      const preview=el('p',visible.slice(0,3).map(t=>
        t.name+(t.experimental?'*':'')+(name==='DECLINING'?' ('+t.count+' из '+total+')':'')).join(', '));preview.className='outlook-preview';
      if(visible.length)content.append(preview,el('p',advice));
      else content.append(el('p','Для предупреждения не хватает подтверждений. Это не исключает спада.'));
      if(declining&&visible.length)content.append(el('p','В ретроспективе фильтр заметил только 3 из 79 спадов.'));
      const details=el('details');
      details.append(el('summary',declining?'Разобрать сигналы ('+group.length+')':'Все технологии ('+group.length+')'));
      const list=el('ul');list.className='outlook-list';
      for(const t of group){
        const item=el('li');
        const status=declining?(unconfirmed(t)?' (без предупреждения)':' (возможен спад)'):'';
        item.append(el('span',t.name+(t.experimental?'*':'')+status),el('span','Вакансий: '+t.count));
        list.append(item);
      }
      details.append(list);content.append(details);
    }else content.append(el('p','В этой группе нет технологий с прогнозом.'));
    line.append(heading,content);block.append(line);
  }
  if(all.some(t=>t.experimental))block.append(el('p','* Предварительная оценка.'));
  return block;
}
function renderForecastMethod(profile){
  const all=trendTechnologies(profile),note=el('div');
  note.className='forecast-method';
  note.append(el('p','Модель: '+profile.forecast_model+'. Изменение в пределах ±10% от уровня 2026 года считается стабильностью.'),
    el('p',profile.forecast_model==='v32'
      ?'Направление и величина изменения для Momentum рассчитываются отдельно. При слабом согласии прогнозов числовая оценка ближе к нулю.'
      :'Направление оценивает модель классификации. Величину изменения для индекса оценивает CatBoost. Оценки могут различаться.'));
  if(profile.forecast_model==='v32'){
    if(profile.history_year===2026){
      const checked=all.filter(t=>t.backtest),misses=checked.filter(t=>t.backtest.predicted!==t.backtest.observed);
      note.append(el('p',checked.length?'Проверка за 2026 год: '+(checked.length-misses.length)+' из '+checked.length+' совпадений направления в этой выборке.':'Нет сопоставимых данных для проверки этой выборки за два года.'));
      if(misses.length)note.append(el('p','Ошибки: '+misses.map(t=>t.name).join(', ')+'.'));
      if(checked.length<all.length)note.append(el('p','Без проверки за 2026 год: '+(all.length-checked.length)+' из '+all.length+'.'));
      note.append(el('p','Прогноз по данным до конца 2025 года сравнивался с опросом 2026 года для технологий нынешней выборки. Прошлые данные также использовались для выбора модели.'));
    }
    note.append(el('p','В 437 проверках за 2024–2026 годы модель выявила 43 из 79 спадов и ошибочно указала на спад 71 раз. Точность оценки профессии пока не измерена.'));
  }
  if(profile.forecast_model==='v32'){
    note.append(el('p','Для предупреждения нужны согласие двух числовых оценок со снижением более чем на 10%, сокращение постоянной аудитории и снижение активности на GitHub или просмотров в Википедии.'),
      el('p','При подборе фильтра прошли три сигнала по двум технологиям. Все три совпали с результатом, 76 спадов фильтр пропустил. Для оценки надёжности нужна новая волна опроса.'));
  }
  if(profile.forecast_model==='v25 median1')note.append(el('p','За 2024–2026 годы выявлено 27 из 44 спадов. Из 86 предупреждений 59 были ложными. В 2026 году выявлено 17 из 25 спадов, 9 из 26 предупреждений были ложными. Эти данные использовались для выбора модели. Точность оценки профессии пока не измерена.'));
  return note;
}
function renderFolio(d) {
  const p=d.profession, m=p.means, rows=d.vacancies, drawer=byId('vac-dossier');
  byId('folio-workspace').hidden=false;
  byId('di-title').textContent=d.query;
  const summary=byId('di-summary'),valid=p.technologies.filter(t=>t.valid);
  // An exact technology query can show its own index, separate from the sample mean.
  const norm=s=>String(s).trim().toLocaleLowerCase('ru-RU');
  const requested=p.query_skill||d.query;
  const exact=p.technologies.find(t=>norm(t.name)===norm(requested));
  const single=Boolean(exact||p.query_skill);
  const components=single?(exact?.valid?exact:null):m;
  const score=components?.decay_index??null;
  const names=new Set(valid.map(t=>t.name));
  const covered=rows.filter(v=>v.technologies?.some(name=>names.has(name))).length;
  const extraCount=valid.filter(t=>t.experimental).length;
  const head=el('div');head.className='result-overview';
  const primary=el('div');primary.className='result-score';
  primary.append(el('span',single?'Индекс технологии':'Индекс устаревания технологий'));
  const value=el('div');value.className='result-value';
  value.append(el('strong',score==null?'Нет оценки':compact(score)));
  if(score!=null){
    value.append(el('span','/ 100'));
    const gauge=el('progress');gauge.max=100;gauge.value=score;gauge.setAttribute('aria-label','Индекс устаревания из 100');
    const legend=el('div');legend.className='result-gauge-labels';legend.append(el('span','0 / Меньше признаков'),el('span','100 / Больше признаков'));
    primary.append(value,gauge,legend);
    const meaning=el('details');meaning.className='index-meaning';meaning.append(el('summary','Что означает этот балл?'),el('p', exact?'Оценка признаков снижения актуальности технологии по опросам и прогнозу.':'Среднее по оценённым технологиям из вакансий. Каждый навык имеет одинаковый вес. Меньший балл означает меньше признаков устаревания.'));meaning.append(el('p','Это не вероятность потери работы и не прогноз исчезновения профессии.'));primary.append(meaning);
  }else primary.append(value,el('p',single
    ?(exact?'Для этой технологии недостаточно данных.':'В описаниях найденных вакансий нет явных упоминаний '+requested+'.')
    :'Для расчёта нужны минимум три технологии с индексом. Попробуйте расширить поиск.'));
  if(exact){
    const own=el('p',exact.valid && outlookLabels[exact.forecast]?'Прогноз для '+exact.name+': '+direction(exact).toLowerCase()+'. '+guidance(exact):'Упоминаний в выборке: '+exact.count+'.');
    own.className='exact-trend';primary.append(own);
    if(exact.experimental && exact.valid)primary.append(el('p','Индекс предварительный.'));
    if(m.decay_index!=null)primary.append(el('p','Среднее по технологиям выборки: '+compact(m.decay_index)+' из 100.'));
  }
  const evidence=el('div');evidence.className='result-evidence';
  const evidenceLabel=el('h3','Основа оценки');
  const metrics=el('dl');
  for(const [label,num,total] of [['Технологий с индексом',p.matched,p.total],['Вакансий с оценёнными технологиями',covered,rows.length]]){
    const stat=el('div'),count=el('dd');count.append(el('b',compact(num)),el('span',' из '+compact(total)));stat.append(el('dt',label),count);metrics.append(stat);
  }
  evidence.append(evidenceLabel,metrics);
  if(extraCount)evidence.append(el('p','Предварительных оценок: '+extraCount+'.'));
  if(p.warning)evidence.append(el('p',p.warning));
  head.append(primary,evidence);summary.replaceChildren(head);
  const actions=el('div');actions.className='result-actions';
  if(single)actions.setAttribute('aria-label','Технологии из найденных вакансий');
  if(p.forecast_model && trendTechnologies(p).length)actions.append(renderOutlook(p,rows.length));
  if(valid.length){
    const leaders=[...valid].sort((a,b)=>b.decay_index-a.decay_index || b.count-a.count).slice(0,3);
    const top=el('section');top.className='risk-sources';top.append(el('h3','Навыки с самым высоким индексом'),el('p','Откройте навык, чтобы увидеть прогноз и вакансии.'));
    for(const t of leaders){
      const item=el('details'),head=el('summary');
      const label=el('span');label.className='risk-name';label.append(el('b',t.name),el('small','В '+t.count+' из '+rows.length+' вакансий'+(t.experimental?' (предв. оценка)':'')));
      const di=el('span',Number(t.decay_index.toFixed(1)).toLocaleString('ru-RU')+' / 100');di.className='risk-value';head.append(label,di);item.append(head);
      item.addEventListener('toggle',()=>{
        if(!item.open || item.children.length>1)return;
        const explanation=el('div');explanation.className='risk-detail';
        explanation.append(el('p','Прогноз популярности к '+(p.forecast_year||2027)+' году: '+direction(t)+'.'));
        explanation.append(el('p','Навык встречается в '+compact(100*t.count/rows.length)+'% найденных вакансий.'));
        if(t.count<3)explanation.append(el('p','Мало упоминаний. Не стоит менять карьерный план только по этой оценке.'));
        if(trendAdvice[t.forecast])explanation.append(el('p','Что делать: '+guidance(t)));
        item.append(explanation,el('small','Примеры вакансий с этим навыком'));
        let shown=0;
        rows.forEach((v,i)=>{
          if(shown>=3 || !v.technologies?.includes(t.name))return;
          const link=el('button',([v['Должность'],v['Компания']].filter(Boolean).join(', ') || 'Вакансия '+(i+1))+' →');
          link.type='button';
          link.onclick=()=>{open(i);drawer.tabIndex=-1;drawer.focus({preventScroll:true});drawer.scrollIntoView({block:'center'});};
          item.append(link);shown++;
        });
      });
      top.append(item);
    }
    actions.append(top);
  }
  if(actions.children.length)summary.append(actions);
  const footer=el('div');footer.className='result-footer';
  showMeasurement(d,footer,single);
  if(footer.children.length)summary.append(footer);

  const method=el('details');method.className='result-method';
  method.append(el('summary','Данные, расчёт и точность прогноза'));
  const time=Date.parse(d.sample_started_at),total=Number.isFinite(d.total_found)&&d.total_found>=rows.length?' из '+fmt(d.total_found):'';
  method.append(el('p','Источник: hh.ru, '+fmt(rows.length)+total+' вакансий'+(Number.isFinite(time)?', '+measurementDate(time):'')+'.'));
  if(d.reused_pages)method.append(el('p','Повторно использовано страниц: '+fmt(d.reused_pages)+'.'));
  method.append(el('p','Индекс не является вероятностью увольнения. Прогноз отражает мировую популярность технологий, а не российский спрос.'));
  showSalary(d,method);
  if(score!=null){
    const scales=el('div');scales.className='di-scales';
    for(const [name,key,weight] of [['Популярность','adoption_index',1],['Динамика','momentum_index',99],['Лояльность','loyalty_index',0]]){
      const block=el('div'),val=components[key];block.append(el('b',name+' ('+weight+'%)'),el('p',compact(val)));
      if(val!=null){const meter=el('progress');meter.max=100;meter.value=val;meter.setAttribute('aria-label',name);block.append(meter,el('small','Вклад в индекс: '+compact(weight*(100-val)/100)+' балла'));}scales.append(block);
    }
    method.append(scales);
  }
  const facts=el('dl');facts.className='measure-notes';
  facts.append(el('dt','Покрытие данных'),el('dd',compact(p.coverage)+'% технологий выборки имеют индекс.'));
  const forecasts=(single?(exact?.valid?[exact]:[]):valid).filter(t=>t.growth!=null);
  if(score!=null && forecasts.length){
    const growth=forecasts.reduce((sum,t)=>sum+t.growth,0)/forecasts.length;
    facts.append(el('dt','Прогноз '+p.momentum_model),el('dd',(growth<0?'Снижение':growth>0?'Рост':'Без изменений')+(growth?' на '+compact(Math.abs(growth))+'%':'')+(single?' для '+exact.name+'.':' в среднем по технологиям с числовым прогнозом.')));
  }
  method.append(facts);
  if(extraCount)method.append(el('p','Предварительные индексы входят в среднее наравне с остальными. Данных для проверки их точности мало.'));
  if(single&&exact?.valid&&exact.forecast!==exact.momentum_status){
    method.append(el('p','Для '+exact.name+' направление прогноза расходится с числовой оценкой для индекса. Учитывайте эту неопределённость.'));
  }
  if(p.forecast_model&&trendTechnologies(p).length)method.append(renderForecastMethod(p));
  summary.append(method);
  byId('calc-name').textContent=single?'Вся выборка по запросу «'+d.query+'»':d.query;
  const ledger=byId('calc-lines');
  ledger.replaceChildren(el('p','Обработано вакансий: '+d.processed_count+'. Технологий найдено: '+p.total+'. В расчёт вошли '+p.matched+'.'));
  if(p.vocabulary_size && p.index_count){
    ledger.append(el('p','В каталоге '+p.vocabulary_size.toLocaleString('ru-RU')+' технологий, у '+p.index_count+' есть годовой индекс. Для остальных показана частота в вакансиях.'));
  }
  if(m.decay_index!=null){
    const sum=valid.reduce((n,t)=>n+t.decay_index,0);
    const equation=el('div');equation.className='ledger-equation';
    for(const [caption,value] of [['Сумма индексов',compact(sum)],['Технологий в расчёте',valid.length],['Средний индекс',compact(m.decay_index)]]){
      const term=el('div');term.append(el('small',caption),el('strong',value));equation.append(term);
    }
    ledger.append(equation,el('p','Каждая технология входит в среднее один раз независимо от количества упоминаний.'));
  }else ledger.append(el('p','Для среднего нужны три технологии с полными данными.'));
  const tech=byId('di-tech');tech.replaceChildren(el('p','Индекс технологии = 0,01 × (100 − Adoption) + 0,99 × (100 − Momentum).'));
  for(const t of p.technologies){
    const detail=el('details');
    if(!t.valid){
      detail.append(el('summary',t.name+' (вакансий: '+t.count+', без индекса)'),
        el('p','Доля упоминаний: '+compact(100*t.count/d.processed_count)+'%. Недостаточно сопоставимых данных для индекса.'));
      tech.append(detail);continue;
    }
    detail.append(el('summary',t.name+' (вакансий: '+t.count+', индекс '+compact(t.decay_index)+')'),
    el('p','Adoption: '+compact(t.adoption_index)+', Momentum: '+compact(t.momentum_index)+', Loyalty: '+compact(t.loyalty_index)+'.'),
    el('p','Направление модели ('+(p.forecast_model||'нет модели')+'): '+(outlookLabels[t.forecast]||'нет данных')+
      (unconfirmed(t)?'. Сигнал не прошёл строгую проверку.':'.')),
    el('p','Для Momentum ('+(p.momentum_model||'нет модели')+'): '+(t.growth==null?'нет данных':compact(t.growth)+'%')+'.'));
    if(t.backtest){
      const check=t.backtest,label=check.predicted===check.observed?'Совпадение':'Ошибка';
      detail.append(el('p',label+' при проверке на 2026 год. Прогноз: '+outlookLabels[check.predicted].toLowerCase()+
        ', по опросу: '+outlookLabels[check.observed].toLowerCase()+' ('+(check.growth>0?'+':'')+compact(check.growth)+'%).'));
    }else if(p.history_year===2026)detail.append(el('p','Нет сопоставимых данных для проверки за 2026 год.'));
    if(t.provider)detail.append(el('p','Опрос объединяет модели одного поставщика. У отдельной модели динамика может отличаться.'));
    if(t.experimental)detail.append(el('p','Предварительный индекс. Доли пользователей и лояльность взяты из опроса 2026 года. Для новых категорий прогноз проверяли только на редакторах.'));
    if(p.momentum_model==='v31' && t.forecast!==t.momentum_status)detail.append(el('p','Направление и числовой прогноз для индекса расходятся.'));
    if(p.momentum_model==='CatBoost' && ((t.forecast==='RISING' && t.growth<0) || (t.forecast==='DECLINING' && t.growth>0)))detail.append(el('p','Модели расходятся в направлении изменения. Процент CatBoost используется только для расчёта индекса.'));
    tech.append(detail);
  }
  if(vacancyMapResize)vacancyMapResize.disconnect();
  drawer.hidden=true;
  const surface=byId('vac-map'),note=byId('map-note'),picker=byId('vac-picker');
  const canvas=el('canvas'),ctx=canvas.getContext('2d');
  canvas.id='vacancy-points';canvas.tabIndex=rows.length?0:-1;
  canvas.setAttribute('aria-label','Вакансии: '+rows.length+' точек. Стрелки выбирают точку, Enter открывает досье.');
  canvas.setAttribute('role','group');
  const svgNS='http://www.w3.org/2000/svg';
  const guides=document.createElementNS(svgNS,'svg'),paper=el('div'),zoomControls=el('div');
  guides.id='vacancy-map-guides';guides.setAttribute('aria-hidden','true');guides.setAttribute('hidden','');
  const rays=Array.from({length:4},()=>{
    const ray=document.createElementNS(svgNS,'path');ray.setAttribute('pathLength','1');guides.append(ray);return ray;
  });
  paper.className='vacancy-map-background';paper.setAttribute('aria-hidden','true');
  zoomControls.className='vacancy-map-zoom';zoomControls.setAttribute('role','group');zoomControls.setAttribute('aria-label','Масштаб карты');
  function zoomButton(label,icon){
    const button=el('button',icon);button.type='button';button.setAttribute('aria-label',label);
    zoomControls.append(button);return button;
  }
  const minus=zoomButton('Уменьшить карту','−'),plus=zoomButton('Увеличить карту','+');
  surface.replaceChildren(paper,canvas,guides,zoomControls);
  const choices=document.createDocumentFragment();choices.append(new Option('Выберите объявление',''));
  rows.forEach((v,i)=>{
    const city=v['Город'];
    choices.append(new Option(v['Должность']+' ('+city+')',String(i)));
  });
  picker.replaceChildren(choices);
  byId('map-label').textContent=d.query;
  note.textContent='Одна точка соответствует одной вакансии. Положение условное. Адрес указан в карточке, если он есть в объявлении.';
  let layout=[],positions=[],width=0,height=0,pitch=0,radius=0,hover=-1,keyboard=-1,animations=[];
  let zoom=1,offsetX=0,offsetY=0,drag=null,ignoreClick=false;
  const maxZoom=4;
  const ink=['#ad3331','#4b7863','#a96a39','#705178','#527883','#76633f','#974962','#7b5439'];
  const halos=ink.map(color=>{
    const sprite=el('canvas');sprite.width=sprite.height=48;
    const c=sprite.getContext('2d'),g=c.createRadialGradient(24,24,0,24,24,24);
    g.addColorStop(0,color+'c0');g.addColorStop(.35,color+'80');g.addColorStop(1,color+'00');
    c.fillStyle=g;c.fillRect(0,0,48,48);return sprite;
  });
  function project(p){return {x:p.x*zoom+offsetX,y:p.y*zoom+offsetY};}
  function showGuide(i,animate=true){
    const p=layout[i];hover=p?i:-1;canvas.dataset.pointHover=String(hover>=0);
    if(!p){
      guides.setAttribute('hidden','');animations.forEach(a=>a.cancel());animations=[];return;
    }
    const {x,y}=project(p);
    if(x<0||x>width||y<0||y>height){showGuide(-1);return;}
    const paths=[`M ${x} 0 V ${y}`,`M ${x} ${height} V ${y}`,`M 0 ${y} H ${x}`,`M ${width} ${y} H ${x}`];
    rays.forEach((ray,j)=>ray.setAttribute('d',paths[j]));
    guides.removeAttribute('hidden');
    if(animate){
      animations.forEach(a=>a.cancel());animations=[];
      if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches)
        animations=rays.map(ray=>ray.animate([{strokeDashoffset:1},{strokeDashoffset:0}],{duration:420,easing:'cubic-bezier(.27,.65,.41,1)'}));
    }
  }
  function arrow(){
    const svg=byId('folio-arrow'),anchor=layout[Number(picker.value)];
    svg.style.visibility='hidden';
    if(!anchor||drawer.hidden||!picker.value)return;
    const rect=svg.parentElement.getBoundingClientRect(),r=canvas.getBoundingClientRect(),box=drawer.getBoundingClientRect(),view=surface.getBoundingClientRect();
    const point=project(anchor);let x=r.left+point.x,y=r.top+point.y;
    if(x<view.left||x>view.right||y<view.top||y>view.bottom)return;
    x-=rect.left;y-=rect.top;
    const stacked=box.top>=view.bottom,ex=stacked?box.left+box.width*.5-rect.left:box.left-rect.left-2,ey=stacked?box.top-rect.top-3:box.top-rect.top+Math.min(155,box.height*.3);
    const dx=ex-x,dy=ey-y;
    byId('arrow-ink').setAttribute('d',stacked?`M ${x} ${y} C ${x} ${y+dy*.48}, ${ex} ${y+dy*.56}, ${ex} ${ey}`:`M ${x} ${y} C ${x+dx*.48} ${y}, ${x+dx*.56} ${ey}, ${ex} ${ey}`);
    byId('arrow-dot').setAttribute('cx',x);byId('arrow-dot').setAttribute('cy',y);svg.style.visibility='visible';
  }
  function open(i,group){
    const v=rows[i];picker.value=String(i);drawer.hidden=false;drawer.replaceChildren();
    const close=el('button','×');close.type='button';close.setAttribute('aria-label','Закрыть досье');close.onclick=()=>{drawer.hidden=true;picker.value='';arrow();};
    drawer.append(close,el('small','ДОСЬЕ  /  '+String(i+1).padStart(3,'0')),el('h2',v['Должность']),el('h3',v['Компания']));
    const fields=el('dl');
    for(const [label,value] of [['Город',v['Город']],['Адрес',v.address],['Метро',v['Метро']],['Вознаграждение',typeof v['Зарплата']==='string'?v['Зарплата'].replaceAll(' · ', ', '):v['Зарплата']],['Требуемый опыт',v['Опыт']],['Технологии',v.technologies.join(', ')]])
      fields.append(el('dt',label),el('dd',value && value!=='—'?value:'Не указано'));
    drawer.append(fields);requestAnimationFrame(arrow);
    if(v.evidence){
      const excerpt=el('p',v.evidence);excerpt.className='study-snippet';
      drawer.append(el('small','ФРАГМЕНТ ОБЪЯВЛЕНИЯ'),excerpt);
    }
    drawer.append(vacancyLink(v['Ссылка']));
    if(group?.length>1){const choices=el('select');group.forEach(q=>choices.add(new Option(rows[q.i]['Должность'],q.i)));choices.value=i;choices.onchange=()=>open(+choices.value,group);drawer.append(el('p','В этой группе: '+group.length),choices);}
  }
  window.vekhaAccount?.results(d);
  picker.onchange=()=>{if(picker.value!=='')open(+picker.value);};
  function scatter(fieldWidth,fieldHeight){
    // Seeded dart throwing: irregular positions, no visible grid or point collisions.
    let seed=2166136261;
    for(const c of String(d.query))seed=Math.imul(seed^c.charCodeAt(0),16777619);
    const random=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return (seed>>>0)/4294967296;};
    if(!seed)seed=1;
    const minGap=Math.sqrt(fieldWidth*fieldHeight/Math.max(1,rows.length))*.51;
    const points=[];
    for(let i=0;i<rows.length;i++){
      let best,bestDistance=-1;
      for(let attempt=0;attempt<24;attempt++){
        const x=random(),y=random();let distance=Infinity;
        for(const p of points){
          const q=((p.x-x)*fieldWidth)**2+((p.y-y)*fieldHeight)**2;
          if(q<distance)distance=q;
          if(distance<=bestDistance)break;
        }
        if(distance>bestDistance){bestDistance=distance;best={x,y};}
        if(distance>=minGap**2)break;
      }
      best.color=Math.floor(random()*ink.length);points.push(best);
    }
    return points;
  }
  function paint(){
    if(!ctx||!width||!height)return;
    const dpr=canvas.width/width;
    ctx.setTransform(dpr,0,0,canvas.height/height,0,0);
    ctx.clearRect(0,0,width,height);
    paper.style.transform=`translate(${offsetX}px,${offsetY}px) scale(${zoom})`;
    const dot=Math.min(8,radius*Math.sqrt(zoom));
    const halo=Math.max(dot*1.6,Math.min(dot*2.85,pitch*zoom*.51));
    for(const p of layout){
      const {x,y}=project(p);
      if(x<-halo||x>width+halo||y<-halo||y>height+halo)continue;
      ctx.drawImage(halos[p.color],x-halo,y-halo,halo*2,halo*2);
      ctx.beginPath();ctx.fillStyle=ink[p.color];ctx.arc(x,y,dot,0,Math.PI*2);ctx.fill();
    }
    canvas.dataset.zoomed=String(zoom>1);
    minus.disabled=zoom<=1;plus.disabled=zoom>=maxZoom;
    showGuide(hover,false);arrow();
  }
  function constrain(){
    offsetX=Math.max(width*(1-zoom),Math.min(0,offsetX));
    offsetY=Math.max(height*(1-zoom),Math.min(0,offsetY));
  }
  function draw(){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!ctx||!w||!h)return;
    if(w===width&&h===height){arrow();return;}
    if(width){offsetX*=w/width;offsetY*=h/height;}
    width=w;height=h;constrain();
    const dpr=Math.min(window.devicePixelRatio||1,2);
    canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);
    const insetX=Math.min(27,width*.10),insetTop=80,insetBottom=62;
    const fieldWidth=width-2*insetX,fieldHeight=Math.max(1,height-insetTop-insetBottom);
    if(!positions.length)positions=scatter(fieldWidth,fieldHeight);
    layout=positions.map(p=>({x:insetX+p.x*fieldWidth,y:insetTop+p.y*fieldHeight,color:p.color}));
    pitch=Math.sqrt(fieldWidth*fieldHeight/Math.max(1,layout.length));
    let minSquared=Infinity;
    for(let i=0;i<layout.length;i++)for(let j=0;j<i;j++)
      minSquared=Math.min(minSquared,(layout[i].x-layout[j].x)**2+(layout[i].y-layout[j].y)**2);
    radius=Math.min(4.5,Math.max(1,pitch*.20),Math.sqrt(minSquared)*.46);
    paint();
  }
  function zoomAt(next,x=width/2,y=height/2){
    next=Math.max(1,Math.min(maxZoom,next));
    if(next===zoom)return;
    const factor=next/zoom;offsetX=x-(x-offsetX)*factor;offsetY=y-(y-offsetY)*factor;
    zoom=next;constrain();showGuide(-1);paint();
  }
  minus.onclick=()=>zoomAt(zoom/1.35);
  plus.onclick=()=>zoomAt(zoom*1.35);
  canvas.addEventListener('wheel',e=>{
    if(!e.ctrlKey&&!e.metaKey&&document.activeElement!==canvas)return;
    e.preventDefault();
    const r=canvas.getBoundingClientRect();
    zoomAt(zoom*Math.exp(-Math.max(-120,Math.min(120,e.deltaY))*.003),e.clientX-r.left,e.clientY-r.top);
  },{passive:false});
  function find(e){
    if(canvas.clientWidth!==width||canvas.clientHeight!==height)draw();
    const rect=canvas.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
    const limit=Math.min(e.pointerType==='touch'?22:13,Math.max(6,pitch*.65*zoom));
    let index=-1,best=limit*limit;
    for(let i=0;i<layout.length;i++){
      const p=project(layout[i]),distance=(p.x-x)**2+(p.y-y)**2;
      if(p.x>=0&&p.x<=width&&p.y>=0&&p.y<=height&&distance<best){best=distance;index=i;}
    }
    return index;
  }
  canvas.onpointerdown=e=>{
    ignoreClick=false;
    if(zoom>1&&e.button===0&&e.isPrimary)drag={id:e.pointerId,x:e.clientX,y:e.clientY,ox:offsetX,oy:offsetY,moved:false};
  };
  canvas.onpointermove=e=>{
    if(drag?.id===e.pointerId){
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(!drag.moved&&Math.hypot(dx,dy)>4){
        drag.moved=true;canvas.setPointerCapture(e.pointerId);canvas.dataset.dragging='true';showGuide(-1);
      }
      if(drag.moved){offsetX=drag.ox+dx;offsetY=drag.oy+dy;constrain();paint();return;}
    }
    if(e.pointerType==='touch')return;
    const i=find(e);if(i!==hover)showGuide(i);
  };
  function finishDrag(e){
    if(drag?.id!==e.pointerId)return;
    ignoreClick=drag.moved;drag=null;delete canvas.dataset.dragging;
  }
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=finishDrag;
  canvas.onpointerleave=canvas.onblur=()=>{showGuide(-1);if(drag&&!drag.moved)drag=null;};
  canvas.onclick=e=>{if(ignoreClick){ignoreClick=false;return;}const i=find(e);if(i>=0){keyboard=i;open(i);} };
  const directions={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
  canvas.onkeydown=e=>{
    if(canvas.clientWidth!==width||canvas.clientHeight!==height)draw();
    const key=e.key,dir=directions[key];
    if(key==='+'||key==='='||key==='−'||key==='-'){e.preventDefault();zoomAt(zoom*(key==='+'||key==='='?1.35:1/1.35));return;}
    if(!rows.length||!(['Enter',' ','Home','End'].includes(key)||dir))return;
    e.preventDefault();
    if(key==='Home')keyboard=0;
    else if(key==='End')keyboard=rows.length-1;
    else if(keyboard<0)keyboard=picker.value===''?0:Number(picker.value);
    else if(dir){
      const origin=layout[keyboard];let next=keyboard,best=Infinity;
      for(let i=0;i<layout.length;i++){
        const dx=layout[i].x-origin.x,dy=layout[i].y-origin.y;
        const along=dx*dir[0]+dy*dir[1],across=dx*dir[1]+dy*dir[0];
        if(along<=0)continue;
        const score=along*along+across*across*3;
        if(score<best){best=score;next=i;}
      }
      keyboard=next;
    }
    const p=project(layout[keyboard]);
    if(p.x<0||p.x>width||p.y<0||p.y>height){offsetX+=width/2-p.x;offsetY+=height/2-p.y;constrain();paint();}
    showGuide(keyboard);
    if(key==='Enter'||key===' ')open(keyboard);
  };
  byId('fit-map').onclick=()=>{zoom=1;offsetX=offsetY=0;showGuide(-1);paint();};
  vacancyMapResize=new ResizeObserver(draw);vacancyMapResize.observe(surface);
  draw();
}
function showSalary(d,summary){
  const groups=d.salary_groups;
  if(!Array.isArray(groups))return;
  const payment=el('details'),matched=groups.reduce((sum,g)=>sum+g.count,0);
  payment.className='pay-groups';
  payment.append(el('summary','Данные об оплате ('+matched+' из '+d.vacancies.length+')'));
  const units={MONTH:'за месяц',HOUR:'за час',SHIFT:'за смену',FLY_IN_FLY_OUT:'за вахту',SERVICE:'за услугу'};
  for(const g of groups){
    const currency=g.currency==='RUR'?'₽':g.currency;
    const caption=[currency,units[g.mode],g.gross?'до налогов':'на руки'].join(', ');
    payment.append(el('p',caption+': '+(g.count>=3?compact(g.median)+' (медиана объявлений)':'Мало данных')+'. Вакансий: '+g.count+', с одной границей оплаты: '+g.one_sided_count+'.'));
  }
  payment.append(el('p','Без суммы: '+d.salary_missing_count+'. Медиана по указанным вилкам и отдельным границам, не фактический доход. Зарплаты не входят в индекс.'));
  summary.append(payment);
}
const measurementKey='sdm-measurements-v1';
function readMeasurements(){
  try{const data=JSON.parse(localStorage.getItem(measurementKey)||'[]');return Array.isArray(data)?data.filter(v=>v && typeof v.query==='string' && typeof v.key==='string' && Number.isFinite(v.di) && Number.isFinite(v.time) && ['113','1','2'].includes(v.area)):[];}catch{return [];}
}
function measurementDate(time){return new Date(time).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});}
function listMeasurements(){
  const box=document.getElementById('saved-searches'),list=box.querySelector('div'),saved=readMeasurements();
  list.replaceChildren();box.hidden=!saved.length;
  for(const item of saved){
    const label=document.createElement('span');label.textContent=item.query+' ('+item.region+'), '+measurementDate(item.time)+', индекс '+compact(item.di);
    const button=document.createElement('button');button.type='button';button.textContent='Проверить снова';
    button.onclick=()=>{const form=document.getElementById('search');if(form.querySelector('button').disabled)return;form.elements.q.value=item.query;form.elements.area.value=item.area;form.requestSubmit();};
    const row=document.createElement('p'),remove=document.createElement('button');
    remove.type='button';remove.textContent='Удалить замер';
    remove.onclick=()=>{
      if(!window.confirm('Удалить сохранённый замер «'+item.query+'»?'))return;
      try{
        const keep=readMeasurements().filter(v=>v.key!==item.key||v.time!==item.time);
        if(keep.length)localStorage.setItem(measurementKey,JSON.stringify(keep));
        else localStorage.removeItem(measurementKey);
        listMeasurements();
        const current=document.querySelector('.measure-save');
        if(current?.dataset.key===item.key){
          current.disabled=false;current.textContent=current.dataset.sample==='true'?'Сохранить среднее по выборке':'Сохранить замер в браузере';current.nextElementSibling.textContent='Замер удалён.';
        }
      }catch{label.textContent='Не удалось удалить замер. Проверьте доступ к хранилищу.';}
    };
    row.append(label,button,remove);list.append(row);
  }
}
function showMeasurement(d,summary,exact=false){
  const di=d.profession.means.decay_index;if(di==null)return;
  const area=d.searchArea,region=Array.from(byId('region-select').options).find(o=>o.value===area)?.textContent||area;
  const key=d.query.trim().toLowerCase()+'|'+area;
  if(d.partial_reason || d.truncated_by_api){
    summary.append(el('p','Выборка неполная. Для сравнения с прошлым замером повторите поиск с более узким запросом или дождитесь полной выдачи.'));return;
  }
  const prev=readMeasurements().find(x=>x.key===key);
  const note=el('p');note.className='measurement-feedback';note.setAttribute('role','status');
  if(prev && !prev.complete)note.textContent='Обновите замер: полнота старой выборки неизвестна.';
  if(prev?.complete && (prev.model!==d.profession.momentum_model || prev.weights!=='1/99/0')){
    note.textContent='Модель изменилась. Сохраните новый замер, чтобы сравнивать результаты одной версии.';
  }else if(prev?.complete){const diff=di-prev.di;note.textContent='С замера '+measurementDate(prev.time)+': '+(diff>0?'+':'')+compact(diff)+' балла. Вакансий: было '+prev.count+', сейчас '+d.processed_count+'.';}
  const button=el('button',exact?(prev?'Обновить среднее по выборке':'Сохранить среднее по выборке'):(prev?'Обновить замер':'Сохранить замер в браузере'));button.type='button';button.className='measure-save';button.dataset.key=key;button.dataset.sample=String(exact);
  button.onclick=()=>{try{
    const item={key,query:d.query,area,region,di,weights:'1/99/0',model:d.profession.momentum_model,count:d.processed_count,time:Date.parse(d.sample_started_at)||Date.now(),complete:true};
    const others=readMeasurements().filter(x=>x.key!==key);
    if(others.length>=25){note.textContent='Сохранено 25 замеров. Удалите один, чтобы добавить новый.';return;}
    localStorage.setItem(measurementKey,JSON.stringify([item,...others]));
    listMeasurements();note.textContent='Замер сохранён в «Мои замеры». Повторите поиск позже для сравнения.';button.disabled=true;
  }catch{note.textContent='Браузер не разрешил сохранение.';}};
  summary.append(button,note);
}
listMeasurements();
