// В каждой сетке одна точка соответствует одной вакансии с тегами.
async function showArchive(){
  const root=byId('hero-dot-frame');
  const percent=new Intl.NumberFormat('ru-RU',{style:'percent',maximumFractionDigits:2});
  const names=new Map([['python','Python'],['sql','SQL'],['pytorch','PyTorch'],['numpy','NumPy'],['c++','C++'],['java','Java'],['mongodb','MongoDB'],['spark','Spark'],['etl','ETL']]);
  try{
    const archive=await fetchData('/api/vacancy-evidence');
    const valid=v=>v && Number.isInteger(v.count) && Number.isInteger(v.total) && v.count>=0 && v.count<=v.total && v.total>0 && v.total<=archive.tagged;
    const series=archive.skills.filter(s=>s.skill && valid(s.early) && valid(s.late) && s.early.total+s.late.total===archive.tagged);
    if(!series.length)throw Error('archive');
    const heading=el('div'),select=el('select'),graphs=el('div'),answer=el('div');
    heading.className='archive-heading';graphs.className='archive-graphs';
    heading.append(el('small','АРХИВ · ВАКАНСИИ В СФЕРЕ ИИ'),select);
    select.setAttribute('aria-label','Технология в архиве вакансий');
    for(const s of series)select.add(new Option(names.get(s.skill)||s.skill,s.skill));
    if(series.some(s=>s.skill==='python'))select.value='python';
    answer.setAttribute('role','status');
    const source=el('details');
    source.append(el('summary','Как читать график'),el('p','Источник — архив российских вакансий hh.ru в сфере ИИ. Из '+fmt(archive.records)+' объявлений у '+fmt(archive.tagged)+' были теги. Период определён по последнему наблюдению. Доли описывают только эту выборку. Изменение состава вакансий тоже влияет на результат.'));
    function period(name,v){
      const block=el('div'),canvas=el('canvas'),ratio=v.count/v.total;
      canvas.width=600;canvas.height=300;
      canvas.setAttribute('aria-hidden','true');
      const ctx=canvas.getContext('2d');
      const columns=Math.ceil(Math.sqrt(2*Math.max(...series.flatMap(s=>[s.early.total,s.late.total]))));
      const pitch=Math.min(canvas.width/columns,canvas.height/Math.ceil(Math.max(...series.flatMap(s=>[s.early.total,s.late.total]))/columns));
      for(let i=0;i<v.total;i++){
        ctx.fillStyle=i<v.count?'#882643':'#c6baaa';
        ctx.beginPath();ctx.arc((i%columns+.5)*pitch,(Math.floor(i/columns)+.5)*pitch,pitch*.34,0,Math.PI*2);ctx.fill();
      }
      block.append(el('span',name),el('strong',percent.format(ratio)),canvas,el('b',fmt(v.count)+' из '+fmt(v.total)));
      graphs.append(block);
    }
    function draw(){
      const s=series.find(row=>row.skill===select.value);
      graphs.replaceChildren();
      period('Ноя 2023 — янв 2024',s.early);period('Фев — апр 2024',s.late);
      const delta=100*(s.late.count/s.late.total-s.early.count/s.early.total);
      const change=s.late.count-s.early.count;
      const direction=change>0?'стало больше на '+change:change<0?'стало меньше на '+Math.abs(change):'столько же';
      const share=delta>0?'выросла на ':delta<0?'снизилась на ':'не изменилась';
      answer.textContent='Вакансий с тегом «'+select.selectedOptions[0].text+'» '+direction+
        (delta*change<0?', но доля ':'. Доля ')+share+(delta?Math.abs(delta).toLocaleString('ru-RU',{maximumFractionDigits:2})+' п. п.':'')+'.';
    }
    root.replaceChildren(heading,graphs,answer,el('small','Одна точка — одно объявление. Бордовым выделен выбранный тег.'),source);
    select.onchange=draw;draw();
  }catch{
    root.replaceChildren(el('p','Архив сейчас недоступен. Можно проверить требования по свежим вакансиям в поиске ниже.'));
  }
}
showArchive();
