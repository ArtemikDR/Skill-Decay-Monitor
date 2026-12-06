const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const R=require('../../dashboard/static/recut/engine.js');
const demo={window:{}};vm.runInNewContext(fs.readFileSync('dashboard/static/recut/demo.js','utf8'),demo);const d=demo.window.RECUT_DEMO;
const m=(lines)=>R.readPlan('id;name;hours;status;teaches;requires\n'+lines.join('\n'));
const j=(lines)=>R.readJobs('id;cohort;group;skills\n'+lines.join('\n'));
const basic=m(['b;Base;8;fixed;sql;','a;A;4;current;excel;','p;P;4;candidate;python;sql','t;T;4;candidate;tableau;python']);
test('demo produces a measured change at same cost',()=>{
 const r=R.solve(R.readPlan(d.plan),R.readJobs(d.jobs),{budget:40});
 const v=r.options[0];assert.equal(v.hours,40);assert.equal(r.currentHours,40);
 assert.ok(v.fitProof.after>v.fitProof.before);assert.ok(v.fitProof.loss.length>0);
 assert.ok(v.checkProof.total>0);assert.ok(v.order.some(x=>x.id==='sql'));
});
test('supports quoted CSV, BOM, newlines and aliases only within spelling normalization',()=>{
 const a=R.readPlan('\ufeffid,name,hours,status,teaches,requires\r\nb,"Name, Inc.",2,fixed,"SQL|sql|  Python",');
 assert.equal(a[0].name,'Name, Inc.');assert.deepEqual(a[0].teaches,['python','sql']);
 assert.equal(j(['a;fit;"line\nnext";sql']).rows[0].group,'line\nnext');
 assert.throws(()=>j(['a;fit;"x;sql']),/кавычка/);
 assert.throws(()=>j(['a;fit;"a"b;sql']),/символ/);
});
test('duplicate IDs never inflate coverage or leak across splits',()=>{
 assert.equal(j(['a;fit;x;sql','a;fit;x;SQL','b;check;x;sql']).duplicates,1);
 assert.throws(()=>j(['a;fit;x;sql','a;check;x;sql']),/повторён/);
 assert.throws(()=>j(['a;fit;x;sql','a;fit;x;excel']),/повторён/);
});
test('unknown mandatory skills stay in denominators',()=>{
 const r=R.solve(basic,j(['a;fit;x;sql|spark','b;fit;x;sql','c;check;x;excel|spark']),{budget:12});
 assert.equal(r.training,2);assert.equal(r.baseScore,1);
 assert.deepEqual(r.unknown,{fit:1,check:1});
});
test('check data cannot change selection or order',()=>{
 const fit=['a;fit;x;sql|python','b;fit;x;python','c;fit;x;excel'];
 const p=R.solve(basic,j([...fit,'k;check;x;excel']),{budget:12});
 const q=R.solve(basic,j([...fit,'k;check;x;python']),{budget:12});
 assert.deepEqual(p.options.map(x=>x.key),q.options.map(x=>x.key));
 assert.equal(p.options[0].checkProof.loss.length,1);assert.equal(q.options[0].checkProof.gain.length,1);
});
test('group guard excludes net losses in any fit group',()=>{
 const data=j(['a;fit;x;excel','b;fit;y;python','c;fit;y;python']);
 const r=R.solve(basic,data,{budget:12});const g=R.solve(basic,data,{budget:12,guard:true});
 assert.equal(r.options[0].fit,2);assert.equal(g.recommendation,null);
 assert.ok(g.viable<r.viable);
});
test('never drops fixed or lets a cyclic prerequisite unlock itself',()=>{
 const p=m(['b;Base;8;fixed;sql;','a;A;4;current;excel;','x;X;4;candidate;x;y','y;Y;4;candidate;y;x','z;Z;4;candidate;z;z']);
 const r=R.solve(p,j(['a;fit;x;x','b;fit;x;sql']),{budget:24});
 assert.ok(r.options.every(v=>v.order.some(m=>m.id==='b')));
 assert.ok(r.options.every(v=>v.order.every(m=>!['x','y','z'].includes(m.id))));
});
test('makes prerequisite ordering explicit',()=>{
 const data=j(['a;fit;x;tableau','b;fit;x;tableau','c;fit;x;sql']);
 const r=R.solve(basic,data,{budget:16});
 assert.deepEqual(r.options[0].order.map(x=>x.id),['b','p','t']);
});
test('reports infeasible budget and no false holdout result',()=>{
 const onlyFit=j(['a;fit;x;sql']);
 assert.equal(R.solve(basic,onlyFit,{budget:7}).feasible,0);
 const r=R.solve(basic,onlyFit,{budget:12});
 assert.equal(r.holdout,0);assert.equal(r.recommendation,null);
 assert.throws(()=>R.solve(basic,onlyFit,{budget:'NaN'}),/Лимит/);
});
test('rejects invalid current curriculum rather than hiding prerequisites',()=>{
 const p=m(['b;Base;8;fixed;sql;python','a;A;4;current;python;sql']);
 assert.throws(()=>R.solve(p,j(['a;fit;x;sql']),{budget:12}),/зависимостей/);
});
test('report inputs are bounded and non-numeric prototypes cannot pollute group counts',()=>{
 const r=R.solve(basic,j(['a;fit;__proto__;sql','b;fit;constructor;python']),{budget:12,guard:true});
 assert.ok(r.feasible>0);
 assert.throws(()=>R.readJobs('x'.repeat(750001)),/750/);
});
test('deterministic ties favour fewer edits, then fewer hours',()=>{
 const p=m(['b;Base;8;fixed;sql;','a;Old;4;current;excel;','p;Short;4;candidate;python;','q;Long;6;candidate;python;']);
 const r=R.solve(p,j(['a;fit;x;python']),{budget:20});
 assert.ok(r.options[0].order.some(m=>m.id==='a')); // One edit: keep the current module.
 assert.ok(r.options[0].order.some(m=>m.id==='p')); // Same skill coverage, cheaper of two candidates.
});
