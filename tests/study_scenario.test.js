const test=require('node:test');
const assert=require('node:assert/strict');
const gaps=require('../dashboard/static/js/study.js');
const {studyScenario,studyChoices}=gaps;
const {parse,dueTime,taskFor}=require('../dashboard/static/js/weekly.js');

test('После фильтра остаются исходные номера досье. Один тег учитывается один раз',()=>{
  const rows=[{}, {Опыт:'Нет опыта',technologies:['SQL','SQL','Git']},
    {Опыт:'1–3',technologies:['Git']},{Опыт:'Нет опыта',technologies:['Git','SQL']},
    {Опыт:'Нет опыта',technologies:[]},{Опыт:'Нет опыта',technologies:['Python']}];
  const d=gaps(rows,new Set(),'Нет опыта');
  assert.deepEqual([d.selected,d.total,d.counts.get('SQL')],[4,3,2]);
  assert.deepEqual(studyChoices(d).best,['Git','SQL']);
  assert.deepEqual(studyScenario(d,'SQL','Git').both,[1,3]);
  assert.deepEqual(studyScenario(d,'Python','Python').added,[5]);
  assert.deepEqual(gaps(rows,new Set(['Git','SQL']),'Нет опыта').covered,[1,3]);
});
test('Сочетания с запятыми и кавычками не сливаются',()=>{
  const d=gaps([{technologies:['A,B','C']},{technologies:['A','B,C']},{technologies:['A','"B"']}],new Set());
  assert.equal(d.pairs.size,3);
  assert.deepEqual(studyScenario(d,'C','A,B').both,[0]);
});
test('Выбранная пара равна максимуму полного перебора для всех 32 профилей',()=>{
  const names=['JS','SQL','C++','C#','Java'];
  const skills=mask=>names.filter((_,i)=>mask&(1<<i));
  const rows=Array.from({length:32},(_,i)=>({technologies:skills(i)}));
  rows.push(...rows.slice(2,7),...rows.slice(10,18),rows[6],rows[6]);
  for(let mask=0;mask<32;mask++){
    const known=new Set(skills(mask)),d=gaps(rows,known);
    const {skills:options,best,gain}=studyChoices(d);
    let maximum=0;
    for(const a of options)for(const b of options){
      const ids=[];
      rows.forEach((v,i)=>{
        if(v.technologies.length && !d.covered.includes(i) && v.technologies.every(s=>known.has(s)||s===a||s===b))ids.push(i);
      });
      const result=studyScenario(d,a,b);
      assert.deepEqual(result.added.sort((x,y)=>x-y),ids);
      maximum=Math.max(ids.length,maximum);
    }
    assert.equal(gain,maximum);
    assert.equal(studyScenario(d,...best).added.length,maximum);
  }
});
test('Ни один из двух навыков не закрывает три пробела',()=>{
  const d=gaps([{technologies:['SQL','Python','Git']}],new Set());
  assert.equal(studyChoices(d).gain,0);
  assert.deepEqual(d.missingBySkill.get('Git'),[0]);
  assert.equal(gaps([{technologies:null},{technologies:'JS'}],new Set()).total,0);
});
test('План проверяет структуру, срок, завершение и единственность текущей задачи',()=>{
  const started=new Date(2026,11,27,15).getTime(),due=dueTime(started);
  assert.equal(due,new Date(2027,0,3,15).getTime());
  const task={started,due,query:'Аналитик',experience:'Нет опыта',area:'113',skill:'SQL',task:taskFor('SQL'),done:null};
  assert.match(task.task,/таблицы/);
  const completed={...task,done:due,outcome:'Проверено на десяти строках'};
  assert.deepEqual(parse(null),[]);
  assert.deepEqual(parse(JSON.stringify([task,completed])),[task,completed]);
  for(const sample of [null,{},[task,task],[{...task,area:'42'}],[{...task,due:started}],[{...completed,outcome:'  '}]])
    assert.throws(()=>parse(JSON.stringify(sample)));
});
