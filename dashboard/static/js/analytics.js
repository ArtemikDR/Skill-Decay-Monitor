const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 3});
const fmt = value => value == null ? 'Нет данных' : number.format(value);
function el(tag, text) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  return node;
}
async function fetchData(url) {
  const response = await fetch(url,{signal:AbortSignal.timeout(48000)});
  if (!response.headers.get('content-type')?.includes('application/json')) throw Error('Сервер не ответил. Повторите поиск позже.');
  const data = await response.json();
  if (!response.ok || data.error){
    const err=Error(data.error || 'Не удалось получить данные.');
    err.code=data.error_code;
    err.delay=Number(response.headers.get('Retry-After') || data.retry_after || 3);
    throw err;
  }
  return data;
}
function vacancyLink(value) {
  try {
    const url = new URL(value);
    if (url.protocol==='https:' && (url.hostname==='hh.ru' || url.hostname.endsWith('.hh.ru'))) {
      const link = el('a','Открыть');
      link.href = url.href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      return link;
    }
  } catch {}
  return 'Не указано';
}
function renderVacancies(d) {
  const out = byId('vacancy-result');
  const sampleTime=Date.parse(d.sample_started_at);
  const when=Number.isFinite(sampleTime)?', '+measurementDate(sampleTime):'';
  const total=Number.isFinite(d.total_found) && d.total_found>=d.vacancies.length?' из '+fmt(d.total_found):'';
  out.append(el('b','hh.ru: обработано '+fmt(d.vacancies.length)+total+when));
  if(d.reused_pages)out.append(el('p','Продолжили предыдущий поиск. Повторно использовано страниц: '+fmt(d.reused_pages)+'.'));
  renderFolio(d);
  if (d.partial_reason) out.append(el('p','Получена часть выдачи. '+(d.partial_message || 'Повторите поиск позже.')));
  if (d.truncated_by_api) out.append(el('p','Предел выдачи hh.ru: '+fmt(d.result_limit)+' вакансий.'));
  if (d.from_cache) out.append(el('p','Показан недавно полученный результат.'));

}
byId('search').onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  if(button.disabled) return;
  if(!form.elements.q.value.trim()){
    byId('search-status').textContent='Введите название профессии или технологии.';
    form.elements.q.focus();return;
  }
  button.disabled = true;form.setAttribute('aria-busy','true');
  byId('folio-workspace').hidden=true;
  byId('vacancy-result').replaceChildren();
  const params=new URLSearchParams(new FormData(form));
  const status=byId('search-status'), feedback=byId('search-feedback');
  const context=byId('search-wait-context'), art=byId('search-wait-art');
  byId('search-wait-query').textContent=params.get('q').trim();
  byId('search-wait-region').textContent=form.elements.area.selectedOptions[0]?.textContent.trim() || '';
  feedback.classList.add('is-searching');
  context.hidden=false;art.hidden=false;
  status.textContent='Ищем вакансии на hh.ru';
  const notice=setTimeout(()=>{
    if(status.textContent==='Ищем вакансии на hh.ru')status.textContent='Поиск продолжается. Ждём ответ hh.ru.';
  },15000);
  try {
    const url='/api/vacancies?'+params;
    let d;
    for(let retry=0; ;retry++){
      try{d=await fetchData(url);break;}
      catch(err){
        if(err.code!=='busy' || retry>=5 || !(err.delay>0 && err.delay<=5))throw err;
        byId('search-status').textContent='Поиск занят. Повторим запрос через '+err.delay+' сек.';
        await new Promise(resolve=>setTimeout(resolve,err.delay*1000));
        status.textContent='Ищем вакансии на hh.ru';
      }
    }
    if(!d.vacancies?.length){
      byId('search-status').textContent='Вакансий не найдено. Попробуйте более общее название или выберите «Вся Россия».';
      return;
    }
    d.searchArea=params.get('area');
    renderVacancies(d);
    byId('search-status').textContent = '';
  } catch (err) {
    byId('search-status').textContent = err.name==='TimeoutError'?'Поиск занял слишком много времени. Повторите запрос.':
      err instanceof TypeError?'Не удалось получить данные. Проверьте соединение и повторите поиск.':err.message;
  }
  finally {
    clearTimeout(notice);
    context.hidden=true;art.hidden=true;feedback.classList.remove('is-searching');
    button.disabled = false;form.removeAttribute('aria-busy');
  }
};

// Only allow form submission when the search and result renderer are both available.
if(typeof renderFolio==='function' && typeof measurementDate==='function'){
  const readyForm=byId('search');
  readyForm.dataset.searchReady='true';
  readyForm.querySelector('button[type="submit"]').disabled=false;
  byId('search-status').textContent='';
}

// Search shortcuts: same form, same request path.
const professionForm=document.getElementById('search');
window.selectLabProfession = key => {
  if(professionForm.querySelector('[type=submit]').disabled) return;
  const chip=[...document.querySelectorAll('#quick-chips button')].find(b=>b.dataset.prof===key);
  document.getElementById('profession-input').value=chip?.dataset.query || ({python:'Python-разработчик',ds:'Data Scientist',devops:'DevOps-инженер',pm:'Product Manager'})[key] || key;
  if(chip)document.getElementById('region-select').value='113';
  professionForm.requestSubmit();
};
document.querySelectorAll('#quick-chips button').forEach(b=>b.onclick=()=>window.selectLabProfession(b.dataset.prof));
