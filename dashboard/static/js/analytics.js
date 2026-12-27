const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 3});
const fmt = value => value == null ? 'Нет данных' : number.format(value);
const labels = {RISING:'Растущий', STABLE:'Стабильный', DECLINING:'Угасающий', OBSOLETE:'Устаревающий', UNKNOWN:'Недостаточно данных'};
function el(tag, text) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  return node;
}
function table(headings, rows) {
  const box = el('div');
  box.className = 'scroll-table';
  const grid = el('table');
  const header = grid.createTHead().insertRow();
  headings.forEach(title => header.append(el('th',title)));
  const body = grid.createTBody();
  rows.forEach(values => {
    const row = body.insertRow();
    values.forEach(value => row.insertCell().append(value ?? '—'));
  });
  box.append(grid);
  return box;
}
function readings(values) {
  const grid = el('div');
  grid.className = 'readings';
  for (const [title,value] of values) {
    const item = el('div',title);
    item.className = 'reading';
    item.append(el('strong',value));
    grid.append(item);
  }
  return grid;
}
async function fetchData(url) {
  const response = await fetch(url);
  if (!response.headers.get('content-type')?.includes('application/json')) throw Error('Сервер не ответил. Попробуй позже.');
  const data = await response.json();
  if (!response.ok || data.error) throw Error(data.error || 'Не удалось получить данные.');
  return data;
}
let histories = {};
function renderHistory() {
  const out = byId('history-result');
  out.replaceChildren();
  for (const name of new Set([byId('skill').value,byId('second').value].filter(Boolean))) {
    const h = histories[name];
    out.append(el('h3',name));
    if (h.error) {
      out.append(el('p',h.error + ' · Записей: ' + fmt(h.total_vacancies)));
      continue;
    }
    out.append(readings([['Decay Index',fmt(h.decay_index)],['Записей',fmt(h.total_vacancies)],['Изменение зарплаты',fmt(h.salary_growth_rate)+' %'],['Изменение числа записей',fmt(h.demand_velocity)+' ×']]));
    out.append(el('p','Категория по модели: '+labels[h.classification]));
    if (h.vacancy_counts.some(count => count < 10)) out.append(el('p','Малая выборка: хотя бы за один год найдено меньше 10 записей. Индекс чувствителен к отдельным наблюдениям.'));
    const chart = el('div');
    chart.className = 'spark';
    chart.setAttribute('aria-hidden','true');
    const max = Math.max(...h.median_salaries,1);
    h.years.forEach((year,i) => {
      const bar = el('span');
      bar.style.height = (100*h.median_salaries[i]/max)+'%';
      bar.title = year+' · '+fmt(h.median_salaries[i])+' USD';
      chart.append(bar);
    });
    out.append(el('h3','Медианная зарплата по годам'),chart,table(['Год','Медиана, USD','Записей'],h.years.map((year,i)=>[year,fmt(h.median_salaries[i]),fmt(h.vacancy_counts[i])])));
  }
}
async function loadHistory() {
  try {
    const data = await fetchData('/api/history');
    histories = data.skills;
    window.dispatchEvent(new Event('history-ready'));
  } catch { byId('guess-question').textContent='История зарплат временно недоступна.'; }
}
loadHistory();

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
  return '—';
}
function renderVacancies(d) {
  const out = byId('vacancy-result');
  renderFolio(d);
  renderSalary(d.salary_groups);
  if(d.snapshot_time) out.append(el('p','Замер: '+new Date(d.snapshot_time).toLocaleString('ru-RU')));
  if (d.partial_reason) out.append(el('p','Получена часть выдачи. '+(d.partial_message || 'Повтори поиск позже.')));
  if (d.truncated_by_api) out.append(el('p','Предел выдачи hh.ru — '+fmt(d.result_limit)+' вакансий.'));
  if (d.from_cache) out.append(el('p','Показан недавно полученный результат.'));

}
byId('search').onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  if(button.disabled) return;
  button.disabled = true;
  byId('folio-workspace').hidden=true;
  byId('vacancy-result').replaceChildren();
  byId('search-status').textContent = 'Получаем страницы выдачи hh.ru…';
  try {
    const params=new URLSearchParams(new FormData(form));
    const d=await fetchData('/api/vacancies?'+params);
    d.searchArea=params.get('area');
    renderVacancies(d);
    byId('search-status').textContent = '';
  } catch (err) { byId('search-status').textContent = err.message; }
  finally { button.disabled = false; }
};

function renderSalary(data){
  const out=byId('salary-summary');
  out.replaceChildren(el('h3','Зарплаты в выборке'));
  if(!data) {out.append(el('p','Зарплатных данных нет.'));return;}
  const tax={gross:'До налогов',net:'После налогов',unknown:'Налоговый статус неизвестен'};
  out.append(el('p','Без зарплаты: '+fmt(data.without_salary)+' из '+fmt(data.total)+'. Сравниваем отдельно период, валюту и налоговый статус. Медиана по полным вилкам при наличии не менее трёх.'));
  if(!data.groups.length) return;
  const period={MONTH:'Месяц',YEAR:'Год',HOUR:'Час',DAY:'День',WEEK:'Неделя',PROJECT:'Проект',SHIFT:'Смена',SERVICE:'Услуга',unknown:'Не указан'};
  out.append(table(['Валюта','Период','Налоговый статус','Вакансий','Односторонних','Медиана'],data.groups.map(g=>[g.currency,period[g.period]||g.period,tax[g.tax],fmt(g.count),fmt(g.one_sided),g.median==null?'Мало данных':fmt(g.median)])));
}
