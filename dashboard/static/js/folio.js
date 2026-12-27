let vacancyMapResize;
const compact = value => value == null ? 'Нет данных' : Number(value.toFixed(2)).toLocaleString('ru-RU');
function renderFolio(d) {
  const p=d.profession, m=p.means, rows=d.vacancies, drawer=byId('vac-dossier');
  byId('folio-workspace').hidden=false;
  byId('di-title').textContent=d.query;
  const summary=byId('di-summary');
  summary.replaceChildren(el('small','DECAY INDEX ПРОФЕССИИ'),el('strong',m.decay_index==null?'Недостаточно данных':compact(m.decay_index)+' / 100'));
  const scales=el('div');scales.className='di-scales';
  for(const [name,key,weight] of [['Adoption','adoption_index',15],['Momentum','momentum_index',55],['Loyalty','loyalty_index',30]]){
    const block=el('div'), val=m[key];
    block.append(el('b',name+' · '+weight+'%'),el('p',compact(val)));
    if(val!=null){const meter=el('progress');meter.max=100;meter.value=val;block.append(meter,el('small','Вклад: '+compact(weight*(100-val)/100)+' балла'));}
    scales.append(block);
  }
  summary.append(scales);
  const facts=el('dl');facts.className='measure-notes';
  const line=(label,text)=>facts.append(el('dt',label),el('dd',text));
  line('Каталог Вехи',p.indexed_catalog+' технологий с исходными данными DI и '+p.observed_catalog+' технологий с наблюдениями, без рассчитанного DI.');
  line('Основа расчёта',p.matched+' из '+p.total+' технологий имеют полные данные · '+compact(p.coverage)+'% выборки.');
  const forecasts=p.technologies.filter(t=>t.valid && t.growth!=null);
  if(m.decay_index!=null && forecasts.length){
    const growth=forecasts.reduce((sum,t)=>sum+t.growth,0)/forecasts.length;
    line('Прогноз на 2027 год',(growth<0?'Снижение':growth>0?'Рост':'Без изменений')+(growth?' на '+compact(Math.abs(growth))+'%':'')+' в среднем по технологиям с прогнозом.');
  }
  summary.append(facts);
  showMeasurement(d,summary);
  if(p.warning)summary.append(el('p',p.warning));
  byId('calc-name').textContent=d.query;
  const ledger=byId('calc-lines'),valid=p.technologies.filter(t=>t.valid);
  ledger.replaceChildren(el('p','Обработано вакансий: '+d.processed_count+'. Найдено уникальных технологий: '+p.total+'. В расчёт вошли '+p.matched+'.'));
  if(m.decay_index!=null){
    const sum=valid.reduce((n,t)=>n+t.decay_index,0);
    const equation=el('div');equation.className='ledger-equation';
    for(const [caption,value] of [['Сумма индексов',compact(sum)],['Технологий в расчёте',valid.length],['Индекс профессии',compact(m.decay_index)]]){
      const term=el('div');term.append(el('small',caption),el('strong',value));equation.append(term);
    }
    ledger.append(equation,el('p','У каждой технологии один голос. Например, '+valid[0].name+' упоминается в '+valid[0].count+' вакансиях, но её '+compact(valid[0].decay_index)+' балла прибавляются к сумме только один раз.'));
  }else ledger.append(el('p','Для среднего нужны три технологии с полными данными.'));
  const tech=byId('di-tech');tech.replaceChildren(el('p','Каждая совпавшая технология входит в среднее один раз. Индекс технологии = 0,15 × (100 − Adoption) + 0,55 × (100 − Momentum) + 0,30 × (100 − Loyalty).'));
  for(const t of p.technologies){const detail=el('details');detail.append(el('summary',t.name+' · вакансий: '+t.count+' · DI '+(t.valid?compact(t.decay_index):'индекс пока не рассчитан')),
    el('p','Данные Вехи: '+(t.valid?'полные':'недостаточно')+' · Adoption '+compact(t.adoption_index)+' · Momentum '+compact(t.momentum_index)+' · Loyalty '+compact(t.loyalty_index)),
    el('p','Прогноз технологии: '+(t.forecast||'Нет данных')+' · Изменение распространённости: '+(t.growth==null?'Нет данных':compact(t.growth)+'%')));if(t.observed){const o=t.observed;detail.append(el('p','Опрос Stack Overflow '+o.survey_year+' · использовали '+compact(o.adoption_share_pct)+'% из '+o.answered+' ответивших. Хотят продолжать: '+compact(o.loyalty_pct)+'% среди '+o.loyalty_n+' ответивших пользователей. Это наблюдение, не прогноз.'));if(o.observed_change_pp!=null){detail.append(el('p','Наблюдаемое изменение доли с 2025 по 2026 год: '+compact(o.observed_change_pp)+' п.п. (не Momentum).'));}}
    if(t.watch_token){const watch=el('button','Следить за навыком');watch.type='button';watch.className='btn-outline';watch.onclick=()=>window.vekhaWatch(t.watch_token);detail.append(watch);}tech.append(detail);}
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
  let exactCount=0,centerCount=0;
  const choices=document.createDocumentFragment();choices.append(new Option('Выберите объявление',''));
  rows.forEach((v,i)=>{
    const city=v['Город'];
    choices.append(new Option(v['Должность']+' · '+city,String(i)));
    const exact=Number.isFinite(v.latitude)&&Number.isFinite(v.longitude)&&Math.abs(v.latitude)<=85&&Math.abs(v.longitude)<=180;
    if(exact)exactCount++;
    else if(city==='Москва'||city==='Санкт-Петербург')centerCount++;
  });
  picker.replaceChildren(choices);
  byId('map-label').textContent=d.query;
  note.textContent='Точные адреса: '+exactCount+'. По центру города: '+centerCount+'. Без геопривязки: '+(rows.length-exactCount-centerCount)+'. Все объявления доступны в списке.';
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
    for(const [label,value] of [['Город',v['Город']],['Адрес',v.address],['Метро',v['Метро']],['Вознаграждение',v['Зарплата']],['Требуемый опыт',v['Опыт']],['Технологии',v.technologies.join(', ')]])
      fields.append(el('dt',label),el('dd',value && value!=='—'?value:'Не указано'));
    drawer.append(fields);
    if(v.evidence&&Object.keys(v.evidence).length){
      const evidence=el('details');evidence.append(el('summary','Почему найдены эти навыки'));
      for(const [name,fragment] of Object.entries(v.evidence)){evidence.append(el('p',name+': '+fragment));}
      drawer.append(evidence);
    }
    requestAnimationFrame(arrow);
    drawer.append(vacancyLink(v['Ссылка']));
    if(group?.length>1){const choices=el('select');group.forEach(q=>choices.add(new Option(rows[q.i]['Должность'],q.i)));choices.value=i;choices.onchange=()=>open(+choices.value,group);drawer.append(el('p','В этой группе: '+group.length),choices);}
  }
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
const measurementKey='sdm-measurements-v1';
function readMeasurements(){
  try{const data=JSON.parse(localStorage.getItem(measurementKey)||'[]');return Array.isArray(data)?data:[];}catch{return [];}
}
function measurementDate(time){return new Date(time).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});}
function listMeasurements(){
  const box=document.getElementById('saved-searches'),list=box.querySelector('div'),saved=readMeasurements();
  list.replaceChildren();box.hidden=!saved.length;
  for(const item of saved){
    const label=document.createElement('span');label.textContent=item.query+' · '+item.region+' · '+measurementDate(item.time)+' · DI '+compact(item.di);
    const button=document.createElement('button');button.type='button';button.textContent='Проверить снова';
    button.onclick=()=>{const form=document.getElementById('search');if(form.querySelector('button').disabled)return;form.elements.q.value=item.query;form.elements.area.value=item.area;form.requestSubmit();};
    const row=document.createElement('p');row.append(label,button);list.append(row);
  }
}
function showMeasurement(d,summary){
  const di=d.profession.means.decay_index;if(di==null)return;
  const area=d.searchArea,region=Array.from(byId('region-select').options).find(o=>o.value===area)?.textContent||area;
  const key=d.query.trim().toLowerCase()+'|'+area;
  const prev=readMeasurements().find(x=>x.key===key);
  const note=el('p');note.className='measurement-feedback';note.setAttribute('role','status');
  if(prev){const diff=di-prev.di;note.textContent='С замера '+measurementDate(prev.time)+': '+(diff>0?'+':'')+compact(diff)+' балла · вакансий в выборке '+prev.count+' → '+d.processed_count+'.';}
  const button=el('button',prev?'Обновить сохранённый замер':'Сохранить замер в браузере');button.type='button';button.className='measure-save';
  button.onclick=()=>{try{
    const item={key,query:d.query,area,region,di,count:d.processed_count,time:Date.now()};
    localStorage.setItem(measurementKey,JSON.stringify([item,...readMeasurements().filter(x=>x.key!==key)].slice(0,25)));
    listMeasurements();note.textContent='Замер сохранён. Повторите запрос из списка «Мои замеры», чтобы увидеть изменение.';button.disabled=true;
  }catch{note.textContent='Браузер не разрешил сохранение.';}};
  summary.append(button,note);
}
listMeasurements();
