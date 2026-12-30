// Запуск из корня проекта. Подстановка ответов локальна для страницы теста.
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),path=require('node:path');
const data=JSON.parse(require('node:child_process').execFileSync(process.env.PYTHON||'python',['-B','-m','scripts.study_sample'],{encoding:'utf8',maxBuffer:10*1024*1024}));
(async()=>{
 const browser=await chromium.launch({channel:process.env.SDM_BROWSER||undefined,headless:true});
 try{
 for(const width of [360,768,1440,320,1024]){
 const p=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'}),errors=[];
 const base='http://127.0.0.1:48981',q=x=>p.locator(x);
 p.on('pageerror',e=>{console.error(e.message);errors.push(e.message)});
 let mode='full';
 await p.route('**/*',route=>{
   const u=new URL(route.request().url());
   if(u.origin!==base)return route.abort();
   if(u.pathname==='/api/vacancy-evidence')return route.fulfill({json:require(path.resolve('data/results/vacancy_evidence.json'))});
   if(u.pathname==='/api/history')return route.fulfill({json:{skills:{}}});
   if(u.pathname==='/api/vacancies'){
     if(mode==='error')return route.fulfill({status:504,json:{error:'Время ожидания истекло'}});
     const d=structuredClone(data);
     if(mode==='partial'){d.partial_reason='timeout';d.partial_message='Повторите поиск позже.'}
     if(mode==='empty')d.vacancies=d.vacancies.filter(v=>!v.technologies.length);
     return route.fulfill({json:d});
   }
   if(u.pathname==='/'||u.pathname.startsWith('/static/'))return route.fulfill({path:path.resolve('dashboard',u.pathname==='/'?'static/index.html':u.pathname.slice(1))});
   return route.abort();
 });
 p.setDefaultTimeout(7500);
 await p.goto(base,{waitUntil:'domcontentloaded'});
 const search=async()=>{await q('#profession-input').fill('Архив');await q('#search [type=submit]').click()};
 await q('#hero-dot-frame canvas').first().waitFor();
 assert((await q('#hero-dot-frame [role=status]').innerText()).includes('168'));
 await q('#hero-dot-frame select').selectOption('sql');assert((await q('#hero-dot-frame [role=status]').innerText()).includes('57'));
 await search();await q('#study .study-chart').waitFor();
 await q('.pay-groups summary').click();assert((await q('.pay-groups').innerText()).includes('Без суммы'));
 const check=async id=>assert.deepEqual(await q(id).evaluate(el=>[el.clientWidth,el.scrollWidth]),await q(id).evaluate(el=>[el.clientWidth,el.clientWidth]),id);
 await check('#study');await check('body');
 const bars=async()=>q('#study .study-bar b').allTextContents();
 console.log(width,await bars(),await q('#study .study-selects select').evaluateAll(nodes=>nodes.map(el=>el.value)));
 await q('#study .study-tags button').filter({hasText:/^SQL ·/}).click();
 await q('#study label select').first().selectOption('3-6');
 const choice=q('#study .study-selects select').first();
 await choice.selectOption('Python');
 const proof=q('.study-evidence').first().locator('details').last();
 await proof.locator('summary').click();
 const first=proof.locator('button').first(),title=await first.innerText();
 await first.click();await q('#vac-dossier').waitFor();
 assert(title.includes(await q('#vac-dossier h2').innerText()));assert((await q('#vac-dossier').innerText()).includes('3-6'));
 await q('.study-plan').first().click();await q('#weekly-plan textarea').fill('<b>тест</b>');
 const act=t=>q('#weekly-plan').getByRole('button',{name:t,exact:true}).click();
 await act('Сохранить задачу');
 await p.reload({waitUntil:'domcontentloaded'});
 assert.equal(await q('#weekly-plan h2').innerText(),'Python');
 assert((await q('#weekly-plan').innerText()).includes('<b>тест</b>'));
 await check('#weekly-plan');await check('body');

 await act('Проверить вакансии снова');
 await q('#study .study-chart').waitFor();
 assert.equal(await q('#study label select').first().inputValue(),'3-6');
 assert((await q('#study [role=status]').innerText()).includes('Python'));
 await q('.measure-save').click();await q('#saved-searches summary').click();
 p.once('dialog',d=>d.accept());await q('#saved-searches button').last().click();
 assert(await q('#saved-searches').isHidden());
 await act('Завершить задачу');assert((await q('#weekly-plan [role=status]').innerText()).includes('Запишите'));
 await q('#weekly-plan textarea').fill('Проверил пустую строку');await act('Завершить задачу');
 await p.reload({waitUntil:'domcontentloaded'});
 await q('#weekly-plan summary').click();assert((await q('#weekly-plan article').innerText()).includes('Проверил'));
 await q('#weekly-plan article button').first().click();await act('Оставить');
 await q('#weekly-plan article button').first().click();await act('Да, удалить');
 assert.equal(await p.evaluate(()=>localStorage.getItem('sdm.weekly.v1')),null);
 mode='partial';await search();await q('#study .study-chart').waitFor();
 assert((await q('#vacancy-result').innerText()).includes('часть выдачи'));
 assert.equal(await q('.measure-save').count(),0);
 assert((await q('#study .study-tags [aria-pressed=true]').first().innerText()).includes('SQL'));
 mode='empty';await search();await q('#study').getByText(/не удалось распознать/).waitFor();
 mode='error';await search();await q('#search-status').getByText('Время ожидания истекло').waitFor();assert(await q('#folio-workspace').isHidden());
 if(width===360){
   mode='full';
   await p.addInitScript(()=>Object.defineProperty(window,'localStorage',{get(){throw new Error('denied')}}));
   await p.reload({waitUntil:'domcontentloaded'});await search();await q('#study .study-chart').waitFor();
   await q('#study .study-tags button').first().click();
   assert((await q('#study [role=status]').innerText()).includes('не сохранил'));
   await q('#study .study-plan').first().click();
   assert((await q('#weekly-plan [role=status]').innerText()).includes('недоступен'));
 }
 assert.deepEqual(errors,[]);await p.close();console.log(width,'passed');
 }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
