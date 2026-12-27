(() => {
  const get=id=>document.getElementById(id);
  const dialog=get('profile-dialog');
  const status=get('profile-status');
  const regions={'113':'Вся Россия','1':'Москва','2':'Санкт-Петербург'};
  let state=null, pending=null;
  async function load(){
    const response=await fetch('/api/profile',{cache:'no-store'});
    if(!response.ok) throw Error('Профиль временно недоступен.');
    state=await response.json(); draw();
  }
  async function post(route,body){
    if(!state) await load();
    const response=await fetch('/api/profile/'+route,{
      method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(body)});
    const data=await response.json();
    if(!response.ok) throw Error(data.error||'Действие не выполнено.');
    state=data;draw();
    return data;
  }
  function draw(){
    const signed=Boolean(state.user);
    get('profile-open').textContent=signed?'Профиль':'Войти';
    get('profile-guest').hidden=signed;
    get('profile-member').hidden=!signed;
    if(!signed)return;
    get('profile-identity').textContent=state.user.login;
    get('profile-email').elements.email.value=state.email?.address||'';
    const verified=Boolean(state.email?.verified);
    get('profile-email-status').textContent=verified?'Email подтверждён':'Email не подтверждён';
    get('profile-code').hidden=verified;
    if(verified)get('profile-verify').hidden=true;
    get('profile-code').disabled=state.delivery==='disabled';
    get('profile-delivery').textContent=state.delivery==='test'?'Тестовый режим: письма сохраняются локально, в почтовый ящик не отправляются.':'Доставка пока не подключена. Выбранные навыки сохраняются.';
    const list=get('profile-watches');list.replaceChildren();
    if(!state.watches.length) list.append(document.createTextNode('Пока нет выбранных навыков. Добавьте их из результатов поиска.'));
    for(const watch of state.watches){
      const row=document.createElement('article');
      const label=document.createElement('strong');label.textContent=watch.skill;
      const description=document.createElement('p');description.textContent=watch.query+' · '+regions[watch.area];
      const button=document.createElement('button');button.type='button';button.className='btn-outline';button.textContent='Убрать';
      button.onclick=()=>act(async()=>{await post('watches/remove',{id:watch.id});status.textContent='Навык убран.'});
      row.append(label,description,button);list.append(row);
    }
  }
  async function act(fn){
    status.textContent='';
    try{await fn()}catch(err){status.textContent=err.message||'Ошибка. Попробуйте позже.'}
  }
  async function completePending(){
    if(!pending)return;
    const token=pending;
    await post('watches',{token});pending=null;status.textContent='Навык добавлен в недельный отчёт.';
  }
  get('profile-open').onclick=()=>act(async()=>{if(!dialog.open)dialog.showModal();await load()});
  get('profile-close').onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>{pending=null;status.textContent=''});
  for(const [id,route] of [['profile-login','login'],['profile-register','register'],['profile-email','email'],['profile-verify','email/verify']]){
    get(id).onsubmit=e=>{
      e.preventDefault();const form=e.currentTarget,button=form.querySelector('button');if(button.disabled)return;button.disabled=true;
      act(async()=>{await post(route,Object.fromEntries(new FormData(form)));if(route==='login'||route==='register'){form.reset();await completePending()} if(route==='email/verify') form.reset()}).finally(()=>button.disabled=false);
    };
  }
  get('profile-code').onclick=()=>act(async()=>{await post('email/code',{});get('profile-verify').hidden=false;status.textContent='Тестовое письмо сформировано.'});
  get('profile-logout').onclick=()=>act(async()=>{await post('logout',{});pending=null});
  window.vekhaWatch=token=>act(async()=>{
    pending=token;if(!dialog.open)dialog.showModal();await load();
    if(state.user)await completePending();else status.textContent='Войдите или создайте профиль, чтобы сохранить навык.';
  });
  load().catch(()=>{});
})();
