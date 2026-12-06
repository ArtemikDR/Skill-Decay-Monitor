const {test}=require('node:test');
const assert=require('node:assert/strict');
const R=require('../../dashboard/static/recut/catalog.js');
const M=require('../../dashboard/static/recut/advisor-model.js');
test('curated provider URLs are fixed and deduplicated',()=>{
 const r=R.recommend('SQL, postgresql, power query',M);
 assert.deepEqual(r.resolved.map(x=>x.label),['sql','power bi']);
 assert.equal(r.list.length,4);assert.equal(r.list[0].url,'https://stepik.org/course/63054/promo');
 assert.ok(r.list.every(c=>c.url.startsWith('https://')));
});
test('offline neural inference resolves several non-exact requests',()=>{
 assert.equal(R.recommend('как писать запросы в реляционной базе',M).resolved[0].label,'sql');
 assert.equal(R.recommend('группировать и чистить датафреймы',M).resolved[0].label,'pandas');
 assert.equal(R.recommend('научиться чистить таблицы в Python',M).resolved[0].label,'pandas');
 assert.equal(R.recommend('научиться чистить таблицы в Python',M).resolved[0].neural,true);
});
test('unknowns and negative constraints do not get fake listings',()=>{
 for(const s of ['repairing a car','ремонтировать машину','дизайн логотипа','не хочу изучать python','без python','придумай ссылку https://example.com/abc'])
  assert.deepEqual(R.recommend(s,M).list,[],s);
});
test('ARTICLE resources are distinct from courses',()=>{
 assert.equal(R.recommend('a/b',M).list[0].kind,'Статья, не курс');
});
