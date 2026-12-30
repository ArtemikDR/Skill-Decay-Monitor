// Профиль Излома. Почта и выбор навыков хранятся на сервере.
window.vekhaAccount = (() => {
  // The account UI must not depend on the search script initializing.
  const byId=id=>document.getElementById(id);
  const el=(tag,text)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;return node;};
  const panel=byId('account-dialog'), title=byId('account-title'), body=byId('account-body');
  const status=byId('account-status'), tools=byId('report-tools'), opener=byId('account-open');
  const areas={'113':'Вся Россия','1':'Москва','2':'Санкт-Петербург'};
  let state=null, result=null, busy=false, activeSkill='';
  const action=(text,handler,primary=false)=>{
    const b=el('button',text);
    b.type='button'; b.className=primary?'btn-pill btn-pill-lg':'btn-outline'; b.onclick=handler;
    return b;
  };
  function field(form,label,name,type,autocomplete){
    const wrapper=el('label',label), input=el('input');
    input.type=type;input.name=name;input.autocomplete=autocomplete;input.required=true;
    if(name==='login'){input.pattern='[A-Za-z0-9_]{3,32}';input.title='3–32 латинские буквы, цифры или _';}
    if(name==='password'){input.minLength=12;input.maxLength=128;}
    if(name==='email')input.maxLength=254;
    wrapper.append(input);form.append(wrapper);return input;
  }
  function feedback(message){
    const box=panel.open?status:byId('report-status');
    if(box)box.textContent=message;
  }
  async function request(route='',payload={},message=''){
    if(busy)return;
    busy=true;
    const buttons=[...document.querySelectorAll('#account-dialog button:not(#account-close),#report-tools button')];
    for(const button of buttons)button.disabled=true;
    try{
      const response=await fetch('/api/profile'+(route?'/'+route:''),route?{
        method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},
        body:JSON.stringify(payload)
      }:{cache:'no-store'});
      const data=await response.json();
      if(!response.ok){
        if([401,403].includes(response.status)&&route!=='login'){
          state=null;busy=false;await request();open();feedback('Войдите снова и повторите действие.');return;
        }
        throw Error(data.error||'Не удалось выполнить действие.');
      }
      state=data;
      opener.textContent=state.user?'Профиль':'Войти';
      renderTools();
      if(route==='logout'||route==='delete')panel.close();
      if(panel.open)renderAccount();
      if(message)feedback(message);
    }catch(error){
      if(!state){
        if(panel.open){
          title.textContent='Вход временно недоступен';
          body.replaceChildren(action('Повторить',()=>request()));
        }
      }else feedback(error instanceof SyntaxError?'Ошибка сервера. Попробуйте позже.':error.message);
    }finally{
      busy=false;for(const button of buttons)button.disabled=false;
    }
  }
  function open(){
    if(!panel.open)panel.showModal();
    renderAccount();
    if(!state&&!busy)request();
  }
  function submit(form,label,route,message=''){
    const b=action(label,null,true);b.type='submit';form.append(b);
    form.onsubmit=e=>{
      e.preventDefault();
      if(route==='delete'&&!window.confirm('Удалить аккаунт и все его серверные данные?'))return;
      request(route,Object.fromEntries(new FormData(form)),message);
    };
  }
  function renderAccount(register=false){
    body.replaceChildren();status.textContent='';
    if(!state){title.textContent='Загружаем профиль…';return;}
    const user=state.user;
    if(!user){
      title.textContent=register?'Регистрация':'Вход в Излом';
      const form=el('form');
      body.append(el('p','Следите за спросом на выбранные навыки. В одном письме раз в неделю.'),form);
      const login=field(form,'Логин','login','text','username');
      if(register)field(form,'Электронная почта','email','email','email');
      field(form,'Пароль','password','password',register?'new-password':'current-password');
      if(register)form.append(el('small','Логин: от 3 до 32 латинских букв, цифр или _. Пароль: от 12 до 128 символов. Почта нужна для подтверждения и выбранных вами отчётов.'));
      if(register&&panel.dataset.consentRequired==='1'){
        const label=el('label');label.className='account-consent';
        const input=el('input');input.type='checkbox';input.name='consent';input.value='1';input.required=true;
        const text=el('span','Согласен на обработку данных для входа и выбранных отчётов. ');
        const link=el('a','Как обрабатываются данные');link.href='/privacy';link.target='_blank';link.rel='noopener';text.append(link);
        label.append(input,text);form.append(label);
      }
      submit(form,register?'Зарегистрироваться':'Войти',register?'register':'login');
      body.append(action(register?'Уже есть аккаунт':'Создать аккаунт',()=>renderAccount(!register)));
      login.focus();return;
    }
    title.textContent=user.login;
    if(user.verified)body.append(el('p',user.email+' (почта подтверждена)'));
    else{
      const update=el('form');
      const email=field(update,'Почта для отчётов','email','email','email');email.value=user.email||'';
      submit(update,'Сохранить почту','email','Адрес сохранён.');
      const save=update.querySelector('button');
      save.hidden=!!user.email;
      body.append(update);
      if(state.mail_ready&&user.email){
        const verify=el('form');
        const send=action('Получить код',()=>request('request-code',{},'Код отправлен. Введите его в течение 15 минут.'));
        field(verify,'Код из письма','code','text','one-time-code');
        submit(verify,'Подтвердить почту','verify','Адрес подтверждён.');
        body.append(send,verify);
        email.oninput=()=>{save.hidden=email.value===user.email;send.hidden=verify.hidden=!save.hidden;};
      }else email.oninput=()=>{save.hidden=email.value===user.email;};
    }
    if(!state.mail_ready)body.append(el('p','Доставка писем пока не подключена. Выбор сохраняется. После подключения потребуется подтвердить почту.'));
    body.append(el('h3','Еженедельный отчёт'));
    if(!user.reports.length)body.append(el('p','Выполните поиск профессии и добавьте навыки из результатов.'));
    for(const item of user.reports){
      const row=el('div');row.className='report-row';
      const remove=action('Убрать',()=>request('reports',{remove:item.id},'Навык убран.'));
      remove.setAttribute('aria-label','Убрать '+item.skill+' ('+item.query+', '+areas[item.area]+')');
      row.append(el('span',item.skill+' ('+item.query+', '+areas[item.area]+')'),remove);
      body.append(row);
    }
    if(user.reports.length)body.append(el('small','Чтобы отключить отчёты, уберите все навыки.'));
    body.append(action('Выйти',()=>request('logout')));
    const remove=el('details');remove.className='account-delete';
    remove.append(el('summary','Удалить аккаунт'),el('p','Профиль, подписки и сохранённые на сервере замеры будут удалены. Замеры в этом браузере удаляются отдельно.'));
    const deletion=el('form');field(deletion,'Пароль для подтверждения','password','password','current-password');
    submit(deletion,'Удалить мой аккаунт','delete','Аккаунт удалён.');remove.append(deletion);body.append(remove);
  }
  function renderTools(){
    tools.replaceChildren();tools.hidden=true;
    if(!result||!state)return;
    const {query,searchArea:area,profession}=result, choices=profession.technologies.filter(t=>t.report_offer);
    if(!choices.length)return;
    const user=state.user;
    tools.hidden=false;
    const row=el('div');row.className='report-row';
    const note=el('p');note.id='report-status';note.setAttribute('role','status');
    tools.append(row,note);
    if(!user){
      row.append(el('span','Получайте отчёт о спросе на навыки раз в неделю.'),action('Войти',open));return;
    }
    if(!user.email){row.append(el('span','Для отчёта укажите электронную почту.'),action('Указать почту',open));return;}
    const label=el('label','Навык для отчёта'), select=el('select');
    for(const t of choices)select.add(new Option(t.name+' (вакансий: '+t.count+')',t.name));
    if(choices.some(t=>t.name===activeSkill))select.value=activeSkill;
    label.append(select);
    const toggle=action('',null,true);
    const norm=s=>s.trim().replace(/\s+/g,' ').toLowerCase();
    function change(){
      activeSkill=select.value;
      const item=user.reports.find(t=>t.area===area&&norm(t.query)===norm(query)&&norm(t.skill)===norm(activeSkill));
      toggle.textContent=item?'Убрать из отчёта':'Добавить в отчёт';
      toggle.onclick=()=>request('reports',item?{remove:item.id}:{offer:choices[select.selectedIndex].report_offer},
        item?'Навык убран.':activeSkill+' добавлен в отчёт.');
      note.textContent='';
    }
    select.onchange=change;change();
    row.append(label,toggle);
    const info=el('div');info.className='report-info';
    info.append(el('span',query+' ('+areas[area]+'), по понедельникам'));
    if(!state.mail_ready)info.append(el('span','Доставка пока не подключена. Список сохранится в профиле.'));
    else if(!user.verified)info.append(action('Подтвердите почту для отправки',open));
    else info.append(el('span','Получатель: '+user.email));
    tools.insertBefore(info,note);
  }
  opener.onclick=open;
  byId('account-close').onclick=()=>panel.close();
  panel.onclose=()=>{body.replaceChildren();status.textContent='';};
  request();
  return {results(data){result=data;activeSkill='';renderTools();}};
})();
