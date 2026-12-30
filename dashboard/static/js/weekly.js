// План живёт в этом браузере. В хранилище не попадают тексты вакансий и резюме.
const weeklyPlan=(()=>{
  const key='sdm.weekly.v1';
  const date=time=>new Date(time).toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
  const validText=(s,max)=>typeof s==='string' && s.trim().length>0 && s.length<=max;
  function taskFor(skill){
    switch(skill.toLowerCase()){
      case 'sql':case 'postgresql':case 'mysql':case 'sqlite':case 'microsoft sql server':
        return 'Объединить две таблицы, посчитать число заказов по месяцам и проверить результат на небольшом примере с пропусками.';
      case 'python':case 'pandas':
        return 'Загрузить CSV, убрать дубликаты и вывести сводку по группам. Проверить случай с пустой строкой.';
      case 'linux':
        return 'Разобрать журнал событий в командной строке, подсчитать частоту ошибок и сохранить команды для повторной проверки.';
      case 'git':
        return 'Создать ветку в учебном проекте, внести правку и разрешить конфликт при слиянии. Проверить историю изменений.';
      case 'docker':
        return 'Собрать образ для небольшого приложения и проверить, что оно запускается в чистом контейнере по инструкции.';
      case 'javascript':case 'typescript':case 'react':case 'vue':case 'vue.js':case 'html/css':
        return 'Сделать список с фильтром и состоянием «ничего не найдено». Проверить клавиатурой и на телефоне.';
      case 'fastapi':case 'flask':case 'django':
        return 'Сделать поиск по списку через HTTP. Написать проверки корректного запроса, пустой выдачи и ошибочного ввода.';
      case 'excel':case 'microsoft excel':case 'power bi':case 'tableau':
        return 'Собрать отчёт с фильтром по дате и сверить итог с исходной таблицей за один месяц.';
      default:return 'Выбрать одно требование к навыку «'+skill+'» в объявлении. Выполнить небольшой пример и описать, как проверить результат.';
    }
  }
  function dueTime(now){
    const due=new Date(now);
    due.setDate(due.getDate()+7);
    return due.getTime();
  }
  function parse(raw){
    if(raw===null)return [];
    const items=JSON.parse(raw);
    const validTime=t=>Number.isSafeInteger(t) && t>0 && t<=8640000000000000;
    if(!Array.isArray(items) || items.some((v,i)=>!v || !validText(v.skill,200) ||
      !validText(v.query,120) || !['113','1','2'].includes(v.area) ||
      typeof v.experience!=='string' || v.experience.length>100 || !validText(v.task,500) ||
      !validTime(v.started) || !validTime(v.due) || v.due<=v.started ||
      (v.done===null ? i!==0 : !validTime(v.done) || !validText(v.outcome,300))))throw Error('plan');
    return items;
  }
  function button(label,action){
    const b=el('button',label);
    b.type='button';b.onclick=action;return b;
  }
  let raw=null,items=[],problem='',draft=null;
  function read(){
    try{
      raw=localStorage.getItem(key);items=parse(raw);problem='';
    }catch{
      items=[];problem='План недоступен. Проверьте доступ к хранилищу браузера. Сохранённые данные не изменены.';
    }
  }
  function show(message='',focus=false){
    const root=byId('weekly-plan'),link=byId('weekly-link');
    const active=items[0]?.done===null ? items[0] : null;
    root.hidden=!items.length && !draft && !message && !problem;
    link.hidden=root.hidden;
    root.replaceChildren();
    if(root.hidden)return;
    const status=el('p',problem||message);
    status.setAttribute('role','status');
    function save(next,note){
      try{
        if(localStorage.getItem(key)!==raw){
          draft=null;read();show('План изменён в другой вкладке. Проверьте его перед повторной правкой.',true);return;
        }
        const data=JSON.stringify(next);
        parse(data);
        if(next.length)localStorage.setItem(key,data);
        else localStorage.removeItem(key);
        raw=next.length?data:null;items=next;draft=null;
        show(note,true);
      }catch{status.textContent='Изменения не сохранены. Проверьте доступ и свободное место в браузере.';}
    }
    function remove(item,parent){
      const b=button('Удалить',()=>{
        const accept=button('Да, удалить',()=>save(items.filter(v=>v!==item),'Запись удалена.'));
        const cancel=button('Оставить',()=>{accept.replaceWith(b);cancel.remove();b.focus();});
        b.replaceWith(accept,cancel);cancel.focus();
      });
      b.setAttribute('aria-label','Удалить запись о навыке '+item.skill);parent.append(b);
    }
    function repeat(entry){
      return button('Проверить вакансии снова',()=>{
        const form=byId('search');
        if(form.querySelector('[type=submit]').disabled){status.textContent='Дождитесь окончания поиска.';return;}
        form.elements.q.value=entry.query;form.elements.area.value=entry.area;
        form.dataset.experience=entry.experience;form.dataset.skill=entry.skill;
        form.requestSubmit();
        byId('search-status').scrollIntoView({block:'center'});
      });
    }
    const current=draft||active;
    if(current){
      const region=Array.from(byId('region-select').options).find(o=>o.value===current.area)?.textContent;
      root.append(el('small','ПРАКТИКА НА НЕДЕЛЮ'),el('h2',current.skill),
        el('p',[current.query,region,current.experience||'Любой опыт'].join(' · ')));
      const field=el('textarea');
      field.rows=3;
      const label=el('label',draft?'Что сделаете за семь дней?':'Что получилось? Укажите пример или способ проверки.');
      label.append(field);
      const note=el('p','Записи доступны всем, кто пользуется этим профилем браузера. Не вводите личные данные.');
      note.className='weekly-note';
      const actions=el('div');actions.className='weekly-actions';
      if(draft){
        field.maxLength=500;field.value=taskFor(current.skill);
        actions.append(button('Сохранить задачу',()=>{
          const task=field.value.trim(),started=Date.now();
          if(!task){status.textContent='Опишите задачу.';field.focus();return;}
          save([{...draft,task,started,due:dueTime(started),done:null},...items],'Задача сохранена в браузере.');
        }),button('Отмена',()=>{draft=null;show();byId('study').focus();}));
      }else{
        const end=new Date(active.due);end.setHours(23,59,59,999);
        root.append(el('p',active.task),el('b',(Date.now()>end?'Время подвести итог · срок был ':'Срок до ')+date(active.due)));
        field.maxLength=300;
        actions.append(button('Завершить задачу',()=>{
          const outcome=field.value.trim();
          if(!outcome){status.textContent='Запишите результат, чтобы вернуться к нему позже.';field.focus();return;}
          save([{...active,done:Date.now(),outcome},...items.slice(1)],'Результат сохранён. Отметьте навык в списке, если уверены в нём.');
        }));
        actions.append(repeat(active));remove(active,actions);
      }
      root.append(label,note,actions);
    }
    root.append(status);
    const past=items.filter(v=>v.done!==null);
    if(past.length){
      const history=el('details');history.append(el('summary','Выполненные задачи · '+past.length));
      for(const entry of past){
        const row=el('article');
        row.append(el('b',entry.skill+' · '+date(entry.done)),el('p',entry.task),el('p','Итог — '+entry.outcome));
        remove(entry,row);row.append(repeat(entry));history.append(row);
      }
      root.append(history);
    }
    if(focus){
      root.focus({preventScroll:true});root.scrollIntoView({block:'start'});
    }
  }
  function start(context){
    if(draft){showDraft();return;}
    if(items[0]?.done===null){
      try{if(localStorage.getItem(key)===raw){showDraft();return;}}catch{}
    }
    read();
    if(problem || items[0]?.done===null){
      show('Сначала завершите текущую задачу или удалите её.',true);return;
    }
    draft=context;show('',true);
    function showDraft(){
      const root=byId('weekly-plan');
      root.querySelector('[role=status]').textContent=draft?'Сохраните или отмените начатую задачу.':'Сначала завершите текущую задачу или удалите её.';
      root.focus();root.scrollIntoView({block:'start'});
    }
  }
  if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',()=>{read();if(!problem)show();});
  return {start,taskFor,parse,dueTime};
})();
if(typeof module!=='undefined')module.exports=weeklyPlan;
