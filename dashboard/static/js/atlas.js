(() => {
  const list = byId('survey-list');
  const search = byId('survey-filter');
  const pin = byId('pin-skill');

  let items = [];
  let selected;
  let featured = 0;
  function showPulse() {
    if (!byId('pulse-name')) return;
    const item = items[featured];
    byId('pulse-category').textContent = item.category;
    byId('pulse-name').textContent = item.skill;
    const bars = byId('pulse-bars');
    bars.replaceChildren();
    const max = Math.max(...item.years.map(y => y.share));
    for (const year of item.years) {
      const col = el('div');
      col.className = 'pulse-col';
      const bar = el('span',fmt(year.share*100)+'%');
      bar.className = 'pulse-bar';
      bar.style.height = (year.share/max*95)+'%';
      col.append(bar,el('small',year.year));
      bars.append(col);
    }
  }
  function showSelection() {
    selected = items.find(item => item.key === list.value);
    const panel = byId('survey-detail');
    panel.replaceChildren();
    pin.disabled = !selected || !skillProfile.available();
    if (!selected) { panel.append(el('p','Ничего не найдено. Попробуй другой запрос.')); return; }
    panel.append(el('small',selected.category),el('h3',selected.skill),
      readings([['Индекс снижения',fmt(selected.index)],['Динамика в опросе',({RISING:'Рост',STABLE:'В пределах порога',DECLINING:'Снижение'})[selected.status] || 'Недостаточно данных']]),
      el('p',selected.signal_annual_pct == null ? selected.status_note : 'Среднегодовое изменение по модели: '+fmt(selected.signal_annual_pct)+' %. Доля пользователей за весь период: '+fmt(selected.share_change_pct)+' %, медианная зарплата: '+fmt(selected.salary_change_pct)+' %. '+selected.status_note),
      table(['Год','Упоминания','Ответили','Доля','Медиана, USD','Указали зарплату'],
        selected.years.map(y=>[y.year,fmt(y.mentions),fmt(y.answered),fmt(y.share*100)+'%',fmt(y.salary),fmt(y.paid)])));
    pin.textContent = skillProfile.selection().includes(selected.key) ? 'Убрать из подборки' : 'Сохранить навык';
    pin.setAttribute('aria-pressed',String(skillProfile.selection().includes(selected.key)));
  }
  function filterList(preferred) {
    const matches = items.filter(item => (item.skill+' '+item.category).toLowerCase().includes(search.value.trim().toLowerCase()));
    list.replaceChildren(...matches.map(item=>new Option(item.skill+' · '+item.category,item.key)));
    if (matches.length) list.value = matches.some(item=>item.key===preferred) ? preferred : matches[0].key;
    showSelection();
  }
  function showPins() {
    const box = byId('pins');
    box.replaceChildren();
    for (const key of skillProfile.selection()) {
      const skill = items.find(item=>item.key===key);
      if (!skill) continue;
      const button = el('button',skill.skill+' ↗');
      button.onclick = () => {search.value='';filterList(key);location.hash='observatory';list.focus({preventScroll:true});};
      box.append(button);
    }
    if (!box.childElementCount) {
      const link = el('a','Выбрать первый навык в атласе ↗');
      link.href='#observatory';
      box.append(link);
    }
  }
  window.addEventListener('skill-profile-change', () => {
    if (items.length) {showPins(); showSelection();}
  });
  pin.onclick = async () => {
    try {await skillProfile.toggle(selected.key);}
    catch (error) {notify(error.message);}
  };
  list.onchange = showSelection;
  search.oninput = () => filterList(list.value);
  if (byId('next-pulse')) byId('next-pulse').onclick = () => {if(items.length){featured=(featured+1)%items.length;showPulse();}};
  fetchData('/api/survey').then(data=>{
    items=data.sort((a,b)=>a.skill.localeCompare(b.skill));
    featured=Math.max(0,items.findIndex(item=>item.skill==='Supabase'));
    filterList(items[featured].key);showPulse();showPins();
  }).catch(err=>{
    byId('survey-detail').textContent=err.message;
    if (byId('pulse-name')) byId('pulse-name').textContent='Нет данных';
    byId('pins').textContent='Не удалось загрузить каталог. Обнови страницу.';
  });
})();
