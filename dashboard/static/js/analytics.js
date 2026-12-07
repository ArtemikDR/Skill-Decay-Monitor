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
    const names = Object.keys(histories).sort();
    byId('sample').textContent = fmt(data.records)+' записей · '+data.period.join('–')+' · '+names.length+' навыков. Медианная зарплата в международной выборке — '+fmt(data.median)+' USD.';
    byId('second').append(new Option('Без сравнения',''));
    for (const name of names) for (const id of ['skill','second']) byId(id).append(new Option(name,name));
    if (names.includes('Python')) byId('skill').value = 'Python';
    renderHistory(); window.dispatchEvent(new Event("history-ready"));
    const ranked = names.filter(n=>histories[n].decay_index != null).sort((a,b)=>histories[b].decay_index-histories[a].decay_index);
    byId('ranking').append(table(['Навык','Decay Index','Записей'],ranked.map(n=>[n,fmt(histories[n].decay_index),fmt(histories[n].total_vacancies)])));
  } catch (err) { byId('sample').textContent = err.message; }
}
byId('skill').onchange = byId('second').onchange = renderHistory;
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
  out.append(el('h3',d.query),readings([['Найдено',fmt(d.total_found)],['Обработано',fmt(d.processed_count)],['Медиана зарплаты, ₽',fmt(d.median_salary)],['Средний исторический DI',fmt(d.avg_decay_index)]]));
  out.append(el('p','Справочная оценка по международной истории навыков: '+labels[d.classification]+'. Навыки найдены в '+d.vacancies_with_skills+' вакансиях. Индекс известен для '+d.skills_with_index+' из '+d.top_skills_count+' навыков в топе.'));
  if (d.partial_reason) out.append(el('p','Получена часть выдачи. '+(d.partial_message || 'Повтори поиск позже.')));
  if (d.truncated_by_api) out.append(el('p','Предел выдачи hh.ru — '+fmt(d.result_limit)+' вакансий.'));
  if (d.from_cache) out.append(el('p','Показан недавно полученный результат.'));
  if (d.top_skills.length) out.append(el('h3','Частые навыки'),table(['Навык','Упоминаний','Доля, %','Исторический DI'],d.top_skills.map(s=>[s['Навык'],s['Упоминаний'],fmt(s['Доля вакансий, %']),fmt(s['Decay Index'])])));
  if (Object.keys(d.experience_distribution).length) out.append(el('h3','Требуемый опыт'),table(['Опыт','Вакансий'],Object.entries(d.experience_distribution)));
  let count = 0;
  const list = el('div');
  const more = el('button','Ещё вакансии');
  more.className='btn';
  function showPage() {
    const page = d.vacancies.slice(count,count+25);
    list.append(table(['Должность','Компания','Город','Зарплата','Опыт','Метро','Вакансия'],page.map(v=>[v['Должность'],v['Компания'],v['Город'],v['Зарплата'],v['Опыт'],v['Метро'],vacancyLink(v['Ссылка'])])));
    count += page.length;
    more.hidden = count >= d.vacancies.length;
  }
  more.onclick = showPage;
  out.append(el('h3','Открытые вакансии'),list,more);
  showPage();
}
byId('search').onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  if(button.disabled) return;
  button.disabled = true;
  byId('vacancy-result').replaceChildren();
  byId('search-status').textContent = 'Получаем страницы выдачи hh.ru…';
  try {
    const d = await fetchData('/api/vacancies?'+new URLSearchParams(new FormData(form)));
    renderVacancies(d);
    byId('search-status').textContent = '';
  } catch (err) { byId('search-status').textContent = err.message; }
  finally { button.disabled = false; }
};
