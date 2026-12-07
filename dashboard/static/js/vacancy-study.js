(() => {
  const select = byId('archive-skill');
  const panel = byId('archive-detail');
  const change = x => (x > 0 ? '+' : '') + fmt(x) + ' %';
  fetchData('/api/vacancy-evidence').then(catalog => {
    select.replaceChildren(...catalog.skills.map(row => new Option(row.skill,row.skill)));
    select.value = catalog.skills.some(x => x.skill === 'linux') ? 'linux' : catalog.skills[0].skill;
    function display() {
      const row = catalog.skills.find(x => x.skill === select.value);
      panel.replaceChildren(el('h3',row.status),readings([
        ['Изменение доли вакансий',change(row.demand_pct)],
        ['Изменение относительной зарплаты',change(row.pay_pct)],
        ['Индекс снижения',fmt(row.index)]]));
      panel.append(el('p',row.repeat_note));
      const periods = [['Ноябрь 2023 — январь 2024',row.early],['Февраль — апрель 2024',row.late]];
      panel.append(table(['Период','С тегом / всего с тегами','Доля, %','Указали зарплату'],
        periods.map(([period,part])=>[period,part.count+' / '+part.total,fmt(100*part.share),part.paid])));
    }
    select.onchange = display;
    display();
  }).catch(err=>{panel.textContent=err.message;select.disabled=true;});
})();
