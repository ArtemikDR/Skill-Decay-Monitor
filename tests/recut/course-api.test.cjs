const {test}=require('node:test');
const assert=require('node:assert/strict');
const api=import('../../scripts/recut/course-api.mjs');
const stepik={'search-results':[{course:42,target_type:'course',course_title:'Основы SQL'},{course:42,target_type:'course',course_title:'Дубль'},{course:10,target_type:'lesson',course_title:'Урок'}]};
const oer={hits:{hits:[
 {_source:{id:'https://open.hpi.de/learn/sql',name:'SQL basics',inLanguage:['en'],learningResourceType:[{id:'https://w3id.org/kim/hcrt/course'}]}},
 {_source:{id:'https://invalid.example/path',name:'Bad',learningResourceType:[{id:'https://w3id.org/kim/hcrt/course'}]}},
 {_source:{id:'https://open.hpi.de/learn/other',name:'Article',learningResourceType:[{id:'https://w3id.org/kim/hcrt/textbook'}]}}
]}};
test('limits topics, disallows URLs, HTML, and email syntax',async()=>{
 const A=await api;
 assert.equal(A.topicOf('  Power   BI '),'Power BI');assert.equal(A.topicOf('C++'),'C++');
 for(const bad of ['https://foo.org/a','x@foo.com','<tag>','a','one two three four five six','foo.org/path'])assert.equal(A.topicOf(bad),null);
});
test('extracts only actual course ids and trusted provider links',async()=>{
 const A=await api;assert.equal(A.normalizeStepik(stepik).length,1);assert.equal(A.normalizeStepik(stepik)[0].url,'https://stepik.org/course/42/promo');
 assert.equal(A.normalizeOer(oer).length,1);assert.equal(A.normalizeOer(oer)[0].provider,'openHPI');
});
test('keeps a second provider when first fails and does not fabricate results',async()=>{
 const A=await api;
 const data=await A.search('sql',async(url)=>url.startsWith('https://stepik.org')?new Response(null,{status:429}):Response.json(oer));
 assert.deepEqual(data.sources.map(s=>s.ok),[false,true]);
 assert.equal(data.results.length,1);assert.equal(data.results[0].source,'oersi');
});
test('enriches Stepik with official data and keeps bounded provider requests',async()=>{
 const A=await api;const calls=[];
 const data=await A.search('sql',async(url,params)=>{calls.push([url,params]);
 return Response.json(url.includes('/search-results')?stepik:url.includes('stepik.org')?{courses:[{id:42,summary:'SQL <b>запросы</b>',language:'ru',is_public:true}]}:oer);});
 assert.equal(calls.length,3);assert.ok(calls.every(([u])=>/^https:\/\/(stepik.org|oersi.org)\//.test(u)));
 assert.equal(data.results[0].summary,'SQL запросы');
});
test('endpoint rejects malformed arguments before external calls',async()=>{
 const A=await api;const fn=()=>{throw Error('must not fetch')};
 assert.equal((await A.courseEndpoint(new Request('https://a.example/api/courses?topic='+encodeURIComponent('https://evil.com')),fn)).status,400);
 assert.equal((await A.courseEndpoint(new Request('https://a.example/api/courses',{method:'POST'}),fn)).status,405);
});
