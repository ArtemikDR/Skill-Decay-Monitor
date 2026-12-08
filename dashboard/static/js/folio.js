let vacancyMap;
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
  for(const t of p.technologies){const detail=el('details');detail.append(el('summary',t.name+' · вакансий: '+t.count+' · DI '+compact(t.decay_index)),
    el('p','Данные SDM: '+(t.valid?'полные':'недостаточно')+' · Adoption '+compact(t.adoption_index)+' · Momentum '+compact(t.momentum_index)+' · Loyalty '+compact(t.loyalty_index)),
    el('p','Прогноз технологии: '+(t.forecast||'Нет данных')+' · Изменение распространённости: '+(t.growth==null?'Нет данных':compact(t.growth)+'%')));tech.append(detail);}
  if(vacancyMap)vacancyMap.remove();
  drawer.hidden=true;
  const map=vacancyMap=L.map('vac-map',{scrollWheelZoom:false}).setView([56,55],4);
  const tiles=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(map);
  tiles.once('tileerror',()=>{const hint=el('small',' Часть картографической подложки недоступна. Координаты меток сохранены.');byId('map-note').append(hint);});
  const note=byId('map-note'),picker=byId('vac-picker'), layer=L.layerGroup().addTo(map);
  const cities=new Map(), points=[],centres={'Москва':[55.7558,37.6173],'Санкт-Петербург':[59.9343,30.3351]};
  const seed=Math.random()*360;
  picker.replaceChildren(new Option('Выберите объявление',''));
  rows.forEach((v,i)=>{
    const city=v['Город'];if(!cities.has(city))cities.set(city,(seed+cities.size*137.508)%360);
    picker.add(new Option(v['Должность']+' · '+city,String(i)));
    const exact=Number.isFinite(v.latitude)&&Number.isFinite(v.longitude)&&Math.abs(v.latitude)<=85&&Math.abs(v.longitude)<=180;
    const ll=exact?[v.latitude,v.longitude]:centres[city];
    if(ll)points.push({ll,i,city,exact});
  });
  byId('map-label').textContent=d.query;
  note.textContent='Точные адреса: '+points.filter(p=>p.exact).length+'. По центру города: '+points.filter(p=>!p.exact).length+'. Без геопривязки: '+(rows.length-points.length)+'. Все объявления доступны в списке.';
  const anchors=new Map();
  function arrow(){
    const svg=byId('folio-arrow'),anchor=anchors.get(Number(picker.value));
    svg.style.visibility='hidden';
    if(!anchor||drawer.hidden||!picker.value)return;
    const rect=svg.parentElement.getBoundingClientRect(),r=anchor.getBoundingClientRect(),box=drawer.getBoundingClientRect(),view=byId('vac-map').getBoundingClientRect();
    let x=r.left+r.width/2,y=r.top+r.height/2;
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
    drawer.append(fields);requestAnimationFrame(arrow);
    drawer.append(vacancyLink(v['Ссылка']));
    if(group?.length>1){const choices=el('select');group.forEach(q=>choices.add(new Option(rows[q.i]['Должность'],q.i)));choices.value=i;choices.onchange=()=>open(+choices.value,group);drawer.append(el('p','В этой группе: '+group.length),choices);}
  }
  picker.onchange=()=>{if(picker.value!=='')open(+picker.value);};
  function fit(){if(points.length)map.fitBounds(points.map(p=>p.ll),{padding:[35,45],maxZoom:points.every(q=>!q.exact)?11:15});}
  function draw(){
    anchors.clear();layer.clearLayers();const groups=new Map();
    for(const p of points){const xy=map.project(p.ll);const k=p.city+'|'+Math.floor(xy.x/36)+'|'+Math.floor(xy.y/36);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(p);}
    for(const group of groups.values()){const p=group[0];const dot=el('span',group.length>1?String(group.length):'');dot.style.setProperty('--h',cities.get(p.city));dot.className='glow-pin';
      const marker=L.marker(p.ll,{title:p.city+' · '+group.length,icon:L.divIcon({html:dot,className:'folio-pin',iconSize:[30,30],iconAnchor:[15,15]})}).addTo(layer);
      group.forEach(q=>anchors.set(q.i,marker.getElement()));
      marker.on('click',()=>open(p.i,group));marker.getElement().onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open(p.i,group);}};}
  }
  map.on('move zoomend resize',()=>requestAnimationFrame(arrow)); map.on('zoomend',draw);fit();draw();byId('fit-map').onclick=fit;
  const size=new ResizeObserver(()=>map.invalidateSize());size.observe(byId('vac-map'));map.once('unload',()=>size.disconnect());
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
