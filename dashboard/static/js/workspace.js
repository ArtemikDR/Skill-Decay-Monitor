(() => {
  const id = x => document.getElementById(x);
  const all = s => [...document.querySelectorAll(s)];
  const node = (tag, value) => Object.assign(document.createElement(tag), {textContent:value ?? ''});
  const fmt = n => n == null ? '—' : n.toLocaleString('ru-RU',{maximumFractionDigits:2});
  const field = id('profession-input'), inspector = id('skill-inspector'), slider=id('history-year-slider');
  let rows=[], selected='', mode='ru', filter='all', sort='demand', desc=true, ticket=0, survey, archive;
  const names={grow:'Рост',stable:'В пределах порога',decay:'Снижение',unknown:'Нет оценки'};
  const status = s => ({RISING:'grow',STABLE:'stable',DECLINING:'decay',OBSOLETE:'decay','Рост':'grow','Снижение':'decay'})[s] || (s==='Нет ясного направления'?'unknown':'unknown');
  const regions={ru:'113',msk:'1',spb:'2'};
  const kpis=(values)=>values.forEach(([label,value,note],i)=>{
    const v=id('kpi-'+(i+1)+'-val'); v.previousElementSibling.textContent=label;
    v.textContent=fmt(value);id('kpi-'+(i+1)+'-delta').textContent=note;
  });
  async function data(url){
    const response=await fetch(url);const result=await response.json();
    if(!response.ok || result.error)throw Error(result.error || 'Не удалось получить данные');
    return result;
  }
  function graph(container,points,line,onPick){
    const wrap=id(container);wrap.replaceChildren();
    if(!points.length){wrap.append(node('p','Для этого графика пока нет наблюдений.'));return;}
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 440 175');svg.style.width='100%';
    function shape(tag,attrs){const a=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))a.setAttribute(k,v);svg.append(a);return a;}
    const maxX=Math.max(1,...points.map(p=>p.x)),maxY=Math.max(1,...points.map(p=>p.y));
    const x=p=>44+350*p.x/maxX,y=p=>138-110*p.y/maxY;
    for(const v of [0,.5,1]){const h=138-110*v;shape('line',{x1:42,y1:h,x2:410,y2:h,stroke:'#ddd2ce'});shape('text',{x:1,y:h+4,'font-size':11}).textContent=fmt(maxY*v);}
    if(line)shape('polyline',{points:points.map(p=>x(p)+','+y(p)).join(' '),fill:'none',stroke:'#8b2847','stroke-width':3});
    points.forEach(p=>{const c=shape('circle',{cx:x(p),cy:y(p),r:5,fill:'#8b2847'});const t=document.createElementNS(svg.namespaceURI,'title');t.textContent=p.label+' · '+fmt(p.y);c.append(t);
      if(onPick)c.onclick=()=>onPick(p.label);
      if(line)shape('text',{x:x(p),y:161,'text-anchor':'middle','font-size':12}).textContent=p.label;
    });wrap.append(svg);
  }
  function render(){
    const list=rows.filter(r=>filter==='all'||r.status===filter).sort((a,b)=>{
      const x=a[sort],y=b[sort];return (typeof x==='string'?x.localeCompare(y):((x??-1)-(y??-1)))*(desc?-1:1);
    });
    if(!list.some(r=>r.name===selected))selected=list[0]?.name;
    const chosen=list.find(r=>r.name===selected);
    const pick=name=>{selected=name;render();};
    id('skills-tbody').replaceChildren(...list.map(r=>{const tr=node('tr');tr.onclick=()=>pick(r.name);if(r===chosen)tr.className='is-selected';for(const v of [r.name,fmt(r.demand)+'%',fmt(r.index),fmt(r.salary),names[r.status]])tr.append(node('td',v));return tr;}));
    const bars=id('hbar-list');bars.replaceChildren();
    [...list].sort((a,b)=>b.demand-a.demand).slice(0,6).forEach(r=>{const row=node('button');row.type='button';row.className='hbar-row';row.style.cssText='width:100%;text-align:left;background:transparent;border:0';row.onclick=()=>pick(r.name);
      row.append(node('span',r.name+' · '+fmt(r.demand)+'%'));const track=node('div');track.className='hbar-track';const fill=node('div');fill.className='hbar-fill';fill.style.width=r.demand+'%';track.append(fill);row.append(track);bars.append(row);});
    graph('line-chart-container',(chosen?.series||[]).map(([label,y],x)=>({label,y,x})),true);
    graph('scatter-container',list.filter(r=>r.index!=null).map(r=>({x:r.demand,y:r.index,label:r.name})),false,pick);
    inspector.textContent=chosen?chosen.name+' · '+names[chosen.status]+' · '+chosen.note:'Нет данных для выбранных условий.';
    id('line-chart-title').textContent=(chosen?.name||'Навык')+' · доля, %';
  }
  async function load(live=false){
    const token=++ticket;rows=[];render();inspector.textContent='Загрузка…';
    kpis([['Источник','…',''],['Обработано','—',''],['Зарплата','—',''],['Навыки','—','']]);
    try{
      if(mode==='history'){
        const s=survey ||= await data('/api/survey');if(token!==ticket)return;
        const year=Number(slider.value),q=field.value.trim().toLowerCase();
        rows=s.filter(r=>r.skill.toLowerCase().includes(q)).map(r=>{const a=r.years.find(y=>y.year===year);return {name:r.skill,demand:100*a.share,salary:a.salary,index:year===2025?r.index:null,status:year===2025?status(r.status):'unknown',series:r.years.filter(y=>y.year<=year).map(y=>[y.year,y.share*100]),note:'Указали навык '+a.mentions+' из '+a.answered};});
        kpis([['Источник','Опрос','Stack Overflow · США'],['Год',String(year),'участники опроса'],['Единица зарплаты','USD','годовая медиана по навыку'],['Технологий',rows.length,'по текущему фильтру']]);
      }else if(live){
        const q=field.value.trim();if(!q)throw Error('Введите профессию для поиска.');
        const d=await data('/api/vacancies?'+new URLSearchParams({q,area:regions[id('region-select').value]||'113'}));if(token!==ticket)return;
        rows=d.top_skills.map(r=>({name:r['Навык'],demand:r['Доля вакансий, %'],index:r['Decay Index'],salary:null,status:'unknown',series:[],note:'Упоминаний: '+r['Упоминаний']}));
        kpis([['Найдено',d.total_found,'hh.ru'],['Обработано',d.processed_count,d.partial_message||'полученная выдача'],['Медианная зарплата',d.median_salary,'₽ · по профессии'],['Навыки в топе',rows.length,'текущий срез']]);
      }else{
        const d=archive ||= await data('/api/vacancy-evidence');if(token!==ticket)return;
        rows=d.skills.map(r=>({name:r.skill,demand:100*r.late.share,index:r.index,salary:r.late.median,status:status(r.status),series:[['ноя–янв',100*r.early.share],['фев–апр',100*r.late.share]],note:r.repeat_note}));
        kpis([['Архив вакансий',d.records,'Россия · ноябрь 2023 — апрель 2024'],['С тегами',d.tagged,'объявлений'],['С зарплатой',d.paid,'объявлений'],['Навыков',rows.length,'два периода']]);
      }
      render();
    }catch(e){if(token===ticket)inspector.textContent=e.message;}
  }
  function setMode(next,run=true){
    mode=next;field.value='';field.placeholder=next==='ru'?'Найти профессию на hh.ru':'Найти технологию в опросе';
    id('history-controls').classList.toggle('is-hidden',next!=='history');id('region-select').hidden=next==='history';id('quick-chips').hidden=next==='history';
    all('.mode-tab').forEach(t=>{t.classList.toggle('is-active',t.dataset.mode===next);t.setAttribute('aria-selected',String(t.dataset.mode===next));});
    if(run)load();
  }
  all('.mode-tab').forEach(t=>t.onclick=()=>setMode(t.dataset.mode));
  id('nav-history-btn').onclick=()=>setMode('history');id('nav-market-btn').onclick=()=>setMode('ru');
  window.selectLabProfession=key=>{setMode('ru',false);field.value=all('#quick-chips button').find(b=>b.dataset.prof===key)?.textContent.trim()||key;load(true);};
  all('#quick-chips button').forEach(b=>b.onclick=()=>window.selectLabProfession(b.dataset.prof));
  id('profession-search-form').onsubmit=e=>{e.preventDefault();load(true);};id('region-select').onchange=()=>load(true);
  slider.min=2023;slider.max=2025;slider.oninput=()=>{id('history-year-val').textContent=slider.value;load();};
  id('history-cohort-note').textContent='Опрос Stack Overflow · 2023–2025';id('grade-select').remove();
  const cols=['Навык','Доля, %','Индекс','Медианная зарплата','Динамика'];
  all('#skills-table th').forEach((h,i)=>{h.textContent=cols[i]+' ↕';h.onclick=()=>{sort=['name','demand','index','salary','status'][i];desc=!desc;render();};});
  all('.filter-pill').forEach(b=>b.onclick=()=>{filter=b.dataset.status;all('.filter-pill').forEach(v=>v.classList.toggle('is-active',v===b));render();});
  document.querySelector('#scatter-card .chart-card-title').textContent='Матрица навыков';document.querySelector('#scatter-card .chart-card-sub').textContent='По горизонтали — доля, по вертикали — индекс снижения';
  id('line-chart-sub').textContent='Наблюдаемые периоды выбранного навыка';document.querySelector('.chart-legend')?.remove();
  id('bar-chart-title').textContent='Навыки по доле упоминаний';id('table-title').textContent='Показатели навыков';
  setMode('ru');
})();
