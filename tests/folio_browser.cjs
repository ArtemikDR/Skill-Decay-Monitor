// Run against a local Waitress instance on PORT=48982 (or SDM_TEST_URL).
// Test responses come from the actual Flask endpoint with synthetic vacancy rows.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const cp=require('node:child_process');
const python=process.env.PYTHON||'python';
const fixture=JSON.parse(cp.execFileSync(python,['-c',`
import json, sys
from contextlib import redirect_stdout
from unittest.mock import patch
with redirect_stdout(sys.stderr):
    from dashboard.app import app, client
    skills=['Heroku Webpack MongoDB Rust Python Go JavaScript PostgreSQL Vue Django Scala Laravel Express Lua FastAPI C# Docker Redis Kubernetes', 'Rust Java Python SQL C++ Git Node.js', 'Rust TypeScript React Haskell OCaml Svelte Zig ClickHouse Flask', 'Rust Kotlin HTML/CSS Bash C JavaScript Python', 'Rust Python Go Swift Redis FastAPI']
    raw=[{'id':str(i),'name':'Тестовая вакансия '+str(i),'snippet':{'requirement':skills[i%len(skills)]},'employer':{'name':'Тестовая компания'},'salary':{'from':120000,'to':180000,'currency':'RUR','gross':False}} for i in range(50)]
    with patch.object(client,'search_vacancies',return_value={'items':raw,'found':len(raw)}):
        reply=app.test_client().get('/api/vacancies',query_string={'q':'Разработчик Rust','area':'113'})
    assert reply.status_code==200,reply.status_code
print(json.dumps(reply.get_json(),ensure_ascii=True))
`],{encoding:'utf8',maxBuffer:10*1024*1024}));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,headless:true,args:['--no-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const base=process.env.SDM_TEST_URL||'http://127.0.0.1:48982';
 try{
 for(const width of [320,390,768,1280,1440]){
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:width===1280?'no-preference':'reduce'}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  let scenario='full',releaseFirst,firstGate=new Promise(resolve=>{releaseFirst=resolve;});
  let first=true,retries=0;
  await page.route('**/*',async route=>{
    const u=new URL(route.request().url());if(u.origin!==base)return route.abort();
    if(u.pathname!=='/api/vacancies')return route.continue();
    if(first){first=false;await firstGate;}
    if(scenario==='retry' && retries++===0)return route.fulfill({status:503,headers:{'Retry-After':'1'},json:{error:'Временно занято',error_code:'busy'}});
    if(scenario==='empty')return route.fulfill({json:{vacancies:[]}});
    if(scenario==='error')return route.fulfill({status:504,json:{error:'Время ожидания истекло'}});
    const d=structuredClone(fixture);d.query=u.searchParams.get('q');
    if(scenario==='partial')d.partial_reason='timeout';
    if(d.query==='K8s')d.profession.query_skill='Kubernetes';
    if(d.query==='postgres')d.profession.query_skill='PostgreSQL';
    if(d.query==='PyCharm')d.profession.query_skill='PyCharm';
    if(scenario==='short'){
      d.profession.means={};d.profession.technologies.forEach(t=>{t.valid=t.name==='Rust';});
      d.profession.matched=1;d.profession.coverage=100/d.profession.total;
    }
    if(scenario==='none'){d.profession.means={};d.profession.matched=0;d.profession.coverage=0;d.profession.technologies.forEach(t=>{t.valid=false;});}
    return route.fulfill({json:d});
  });
  await page.goto(base,{waitUntil:'domcontentloaded'});
  const q=id=>page.locator(id);
  assert.equal(await q('#guess').count(),0);
  assert.equal(await q('.hero-brand-panel').count(),0);
  assert(await q('#search-wait-art').isHidden());
  assert.equal(await page.request.get(base+'/static/js/izlom-loader.js').then(r=>r.status()),200);
  if(process.env.SDM_SCREENSHOTS&&[390,1280].includes(width))await q('.hero').screenshot({path:`${process.env.SDM_SCREENSHOTS}/hero-${width}.png`,style:'#header-shell,.scroll-progress{visibility:hidden!important}.hero-line,.hero-lead,.hero-cta-wrap{opacity:1!important;transform:none!important}'});
  await q('.hero-cta-wrap [data-search-focus]').click();
  assert.equal(await page.evaluate(()=>document.activeElement?.id),'profession-input');
  const search=async text=>{await q('#profession-input').fill(text);await q('#search [type=submit]').click();await q('#search-status').waitFor({state:'hidden',timeout:15000}).catch(()=>{});};
  await q('#profession-input').fill('Разработчик Rust');
  await q('#search [type=submit]').click();
  await q('#search-wait-art').waitFor();
  assert.equal(await q('#search-wait-query').innerText(),'Разработчик Rust');
  assert.equal(await q('#search-wait-region').innerText(),'Вся Россия');
  assert(await q('#search-status').innerText().then(s=>s.includes('Ищем вакансии')));
  assert.equal(await q('#search').getAttribute('aria-busy'),'true');
  assert(await q('#search [type=submit]').isDisabled());
  assert(await q('#folio-workspace').isHidden());
  await page.waitForFunction(()=>['webgl','fallback'].includes(document.getElementById('search-wait-art').dataset.renderer));
  if(width===1280){
    const sample=async time=>q('#search-wait-art').evaluate((stage,time)=>{
      if(!stage.previewFrame(time))throw Error('WebGL renderer unavailable');
      return {phase:stage.dataset.phase,flight:Number(stage.dataset.flight)};
    },time);
    assert.equal(await q('#search-wait-art').getAttribute('data-renderer'),'webgl');
    const start=await sample(0),flight=await sample(3),end=await sample(5.7);
    assert.deepEqual(start,{phase:'assembled',flight:0});
    assert.deepEqual(flight,{phase:'floating',flight:1});
    assert.deepEqual(end,{phase:'assembled',flight:0});
    assert.equal(await q('.glass-shard-label').innerText(),'');assert.equal(await q('.glass-label').count(),3);
    if(process.env.SDM_ANIMATION_FRAMES){
      for(let i=0;i<64;i++){
        await sample(i*6/64);
        await q('#search-wait-art').screenshot({path:`${process.env.SDM_ANIMATION_FRAMES}/frame-${String(i).padStart(3,'0')}.png`,style:'#header-shell,.scroll-progress{visibility:hidden!important}'});
      }
    }
  }
  assert(await q('#search-feedback').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  if(process.env.SDM_SCREENSHOTS&&[390,1280].includes(width))await q('#search-feedback').screenshot({path:`${process.env.SDM_SCREENSHOTS}/wait-${width}.png`,style:'#header-shell,.scroll-progress{visibility:hidden!important}'});
  releaseFirst();
  await q('.result-score').waitFor();
  assert(await q('#search-wait-art').isHidden());
  assert.equal(await q('#search').getAttribute('aria-busy'),null);
  const result=await q('.result-value strong').innerText();
  assert.equal(result,Number(fixture.profession.means.decay_index.toFixed(2)).toLocaleString('ru-RU'));
  assert.equal(await q('.outlook-row').count(),3);
  const risk=q('.outlook-row[data-trend=declining]');
  assert.equal(await risk.locator('.outlook-heading span').innerText(),'Предупреждения (2)');
  assert((await risk.locator('.outlook-preview').innerText()).includes('Heroku'));
  assert((await risk.locator('.outlook-preview').innerText()).includes('Webpack'));
  assert(!(await risk.locator('.outlook-preview').innerText()).includes('MongoDB'));
  assert((await risk.locator('.outlook-list').textContent()).includes('MongoDB (без предупреждения)'));
  assert.equal(await q('.risk-sources details').count(),3);
  assert.equal(await q('.result-method').getAttribute('open'),null);assert(await q('.pay-groups').isHidden());assert(await q('#vacancy-result').isHidden());
  assert.equal(await q('.calculation').getAttribute('open'),null);
  assert(!(await q('#di-summary').innerText()).includes('·'));
  assert(!(await q('#di-summary').innerText()).includes('—'));
  assert(await q('.technology-outlook').innerText().then(s=>s.includes('не по числу вакансий')));
  if(process.env.SDM_SCREENSHOTS&&[390,1280].includes(width))await q('.di-sheet').screenshot({path:`${process.env.SDM_SCREENSHOTS}/result-${width}.png`,style:'#header-shell,.scroll-progress{visibility:hidden!important}'});
  for(const name of ['declining','rising','stable']){
    const selector=`.outlook-row[data-trend=${name}]`,group=fixture.profession.technologies.filter(t=>t.valid&&t.forecast===name.toUpperCase());
    if(group.length){await q(`${selector} summary`).click();assert.equal(await q(`${selector} li`).count(),group.length);await q(`${selector} summary`).click();}
  }
  await q('.risk-sources details summary').first().click();assert((await q('.risk-detail').first().innerText()).includes('Что делать:'));await q('.risk-sources details button').first().click();assert(await q('#vac-dossier').isVisible());await q('#vac-dossier button').first().click();
  await q('.result-method>summary').click();assert(await q('.result-method').innerText().then(s=>s.includes('Точность оценки профессии пока не измерена')&&s.includes('v32+')&&s.includes('106 из 153')));
  await q('.pay-groups summary').click();assert((await q('.pay-groups').innerText()).includes('Без суммы'));await q('.pay-groups summary').click();await q('.result-method>summary').click();
  await q('.measure-save').click();assert((await q('.measurement-feedback').innerText()).includes('сохранён'));
  await q('#saved-searches summary').click();page.once('dialog',d=>d.accept());await q('#saved-searches button').last().click();
  const widths=await page.evaluate(()=>[document.documentElement.clientWidth,document.documentElement.scrollWidth]);assert.equal(widths[0],widths[1]);
  assert(await q('.di-sheet').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  await search('Rust');assert((await q('.result-score').innerText()).includes('Индекс технологии'));const rust=fixture.profession.technologies.find(t=>t.name==='Rust');assert(rust.valid);assert.equal(await q('.result-value strong').innerText(),Number(rust.decay_index.toFixed(2)).toLocaleString('ru-RU'));
  await search('MongoDB');
  assert((await q('.exact-trend').innerText()).includes('недостаточно подтверждений'));
  await search('Heroku');
  assert((await q('.exact-trend').innerText()).includes('возможен спад'));
  for(const [alias,name] of [['K8s','Kubernetes'],['postgres','PostgreSQL']]){
    await search(alias);
    const t=fixture.profession.technologies.find(x=>x.name===name);
    assert(t.valid);
    assert.equal(await q('.result-value strong').innerText(),Number(t.decay_index.toFixed(2)).toLocaleString('ru-RU'));
    assert.deepEqual(await q('.di-scales progress').evaluateAll(nodes=>nodes.map(x=>x.value)),[t.adoption_index,t.momentum_index,t.loyalty_index]);
    assert((await q('.measure-notes').textContent()).includes('для '+name+'.'));
  }
  await search('PyCharm');
  assert.equal(await q('.result-value strong').innerText(),'Нет оценки');
  assert.equal(await q('.di-scales').count(),0);
  scenario='short';await search('Разработчик Rust');assert.equal(await q('.result-value strong').innerText(),'Нет оценки');assert((await q('.result-score').innerText()).includes('минимум три'));
  await search('Rust');assert.equal(await q('.result-value strong').innerText(),Number(rust.decay_index.toFixed(2)).toLocaleString('ru-RU'));
  scenario='none';await search('Rust');assert.equal(await q('.result-value strong').innerText(),'Нет оценки');assert.equal(await q('.result-actions').count(),0);
  scenario='partial';await search('Разработчик Rust');assert.equal(await q('.measure-save').count(),0);
  await q('#quick-chips button[data-prof=rust]').click();await q('.result-score').waitFor();assert.equal(await q('#di-title').innerText(),'Разработчик Rust');
  scenario='retry';await q('#profession-input').fill('Rust');await q('#search [type=submit]').click();
  await q('#search-status').getByText(/Повторим запрос/).waitFor();
  assert(await q('#search-wait-art').isVisible());
  await q('.result-score').waitFor();assert(await q('#search-wait-art').isHidden());
  scenario='empty';await q('#profession-input').fill('Пусто');await q('#search [type=submit]').click();
  await q('#search-status').getByText(/Вакансий не найдено/).waitFor();
  assert(await q('#search-wait-art').isHidden());
  scenario='error';await q('#profession-input').fill('Ошибка');await q('#search [type=submit]').click();await q('#search-status').getByText('Время ожидания истекло').waitFor();assert(await q('#folio-workspace').isHidden());assert(await q('#search-wait-art').isHidden());assert(await q('#search [type=submit]').isEnabled());
  assert.deepEqual(errors,[]);await page.close();console.log(width,'passed');
 }
 // Missing JavaScript must not trigger a navigation or a blank result.
 for(const missing of ['analytics.js','folio.js']){
  const page=await browser.newPage({viewport:{width:1280,height:900}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin!==base || u.pathname.endsWith('/'+missing))return route.abort();
    return route.continue();
  });
  await page.goto(base,{waitUntil:'domcontentloaded'});
  const form=page.locator('#search'),button=form.locator('button[type=submit]');
  assert(await button.isDisabled());
  assert((await page.locator('#search-status').innerText()).includes('Модуль поиска не загрузился'));
  await page.locator('#profession-input').fill('Rust');
  await page.locator('#profession-input').press('Enter');
  assert.equal(page.url(),base+'/');
  await form.evaluate(f=>f.requestSubmit()); // Also guard programmatic submit.
  assert.equal(page.url(),base+'/');
  assert((await page.locator('#search-status').innerText()).includes('Модуль поиска не загрузился'));
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('Blocked '+missing+' handled');
 }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
