const {test}=require('node:test');
const assert=require('node:assert/strict');
const S=require('../../dashboard/static/recut/release.js');
const e=(good,bad,total,groups=[])=>({total,gain:Array(good).fill({}),loss:Array(bad).fill({}),groups});
test('exact paired test handles ties, one-sided changes and large examples stably',()=>{
 assert.equal(S.pairedP(0,0),1);assert.equal(S.pairedP(5,5),1);
 assert.ok(Math.abs(S.pairedP(8,0)-.0078125)<1e-10);
 assert.ok(Math.abs(S.pairedP(7,5)-.7744140625)<1e-10);
 assert.ok(S.pairedP(750,745)>.8&&S.pairedP(750,745)<1);
});
test('gate rejects demo, underpowered cohorts, failure to affirm independence and reused sets',()=>{
 assert.equal(S.verdict(e(50,5,100),{demo:true}).code,'demo');
 assert.equal(S.verdict(e(10,0,20),{independent:true}).code,'hold');
 assert.equal(S.verdict(e(50,0,100)).code,'hold');
 assert.equal(S.verdict(e(50,0,100),{independent:true,explore:true}).code,'explore');
});
test('group regression can block a positive aggregate, even when p is small',()=>{
 const p=e(32,3,100,[{name:'BI',total:10,before:8,after:5}]);
 assert.equal(S.verdict(p,{independent:true}).code,'hold');
 assert.equal(S.verdict(p,{independent:true,groupMax:35}).code,'pilot');
 assert.equal(S.verdict(e(2,7,100),{independent:true}).code,'regress');
});
test('same cohort reordered does not become fresh; model change changes candidate key',()=>{
 const j={rows:[{id:'a',cohort:'check',group:'g',skills:['bi','sql']},{id:'b',cohort:'check',group:'g',skills:['sql']}]};
 assert.equal(S.cohortKey(j),S.cohortKey({rows:[...j.rows].reverse()}));
 const v={key:'a'},r={budget:40,guard:false},p=[{id:'a',hours:10,status:'fixed',teaches:['sql'],requires:[]}];
 assert.notEqual(S.candidateKey(r,v,p,'x'),S.candidateKey({...r,budget:41},v,p,'x'));
});
