const {test}=require('node:test');
const assert=require('node:assert/strict');
const S=require('../../dashboard/static/recut/workspace.js');
const R=require('../../dashboard/static/recut/engine.js');
test('aliases normalize both cohorts and plan, traverse chains, deduplicate',()=>{
 const d=S.aliases('MS Excel = Microsoft Excel\nMicrosoft Excel = Excel\nSQL = sql');
 const j=d.jobs({rows:[{skills:['ms excel','excel']},{skills:['microsoft excel']}]});
 assert.deepEqual(j.rows.map(r=>r.skills),[['excel'],['excel']]);
 assert.deepEqual(d.plan([{teaches:['ms excel'],requires:['microsoft excel']}])[0],{teaches:['excel'],requires:['excel']});
 assert.equal(d.count,2);
});
test('rejects cyclic and conflicting synonyms, instead of guessing',()=>{
 assert.throws(()=>S.aliases('a=b\nb=a'),/Цикл/);
 assert.throws(()=>S.aliases('a=b\na=c'),/два/);
 assert.throws(()=>S.aliases('a/b'),/каноническое/);
});
test('module editor serializes raw text faithfully, rejects invalid id',()=>{
 const p=S.patch([],{id:'work-1',name:'A "quote"; name',teaches:'SQL|SQL| Python ',requires:'',hours:6,status:'candidate'});
 assert.deepEqual(R.readPlan(S.planCsv(p)),p);
 assert.throws(()=>S.patch([],{id:'--$bad',name:'M',teaches:'SQL|Python',requires:''}),/ID/);
});
test('project uses an explicit allowlist, validates bounded integer and strings',()=>{
 const a={v:1,name:'Test',plan:'',jobs:'',origin:'',alias:'',budget:40,guard:false,other:'drop'};
 assert.equal(S.project(a).other,undefined);
 assert.throws(()=>S.project({...a,budget:40.2}),/лимит/);
 assert.throws(()=>S.project({...a,origin:'X'.repeat(181)}),/origin/);
 assert.throws(()=>S.project({...a,v:2}),/формат/);
});
test('evidence exports formulas as text',()=>{
 const s=S.evidenceCsv({fitProof:{gain:[{id:'=HYPERLINK("x")',group:'@test',skills:['sql']}],loss:[]},checkProof:{gain:[],loss:[]}});
 assert.match(s,/'=HYPERLINK/);assert.match(s,/'@test/);
 const j=S.jobsCsv([{id:'-123',cohort:'fit',group:'g',skills:['sql']}],true);
 assert.match(j,/'-123/);
});
test('data quality flags outside skills and common patterns without asserting leakage',()=>{
 const a=S.quality([{teaches:['sql']}],{rows:[
  {cohort:'fit',group:'x',skills:['sql','python']},
  {cohort:'check',group:'x',skills:['sql','python']},
  {cohort:'check',group:'y',skills:['sql','power bi']}
 ]});
 assert.equal(a.sharedBundles,1);
 assert.deepEqual(a.unknown,[['python',2],['power bi',1]]);
});
test('pin records aggregate result and module names but not vacancy row IDs',()=>{
 const v={hours:40,add:[{name:'BI'}],remove:[],fitProof:{before:0,after:1,total:2,loss:[],gain:[{id:'PRIVATE'}]},checkProof:{before:0,after:0,total:0,loss:[]}};
 const s=S.scenario('Course','Test period',{budget:40,guard:true},v,false);
 assert.equal(s.fit.after,1);assert.equal(s.guard,true);assert.ok(!JSON.stringify(s).includes('PRIVATE'));
});
