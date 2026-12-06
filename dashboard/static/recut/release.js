(function(root,factory){const v=factory();if(typeof module==='object')module.exports=v;else root.RecutRelease=v;})(globalThis,function(){
'use strict';
function pairedP(gain,loss){
 const n=gain+loss,k=Math.min(gain,loss);
 if(!n||k*2===n)return 1;
 let log=-n*Math.log(2), terms=[log];
 for(let i=1;i<=k;i++){log+=Math.log(n-i+1)-Math.log(i);terms.push(log);}
 const peak=terms[terms.length-1];
 return Math.min(1,2*Math.exp(peak+Math.log(terms.reduce((s,x)=>s+Math.exp(x-peak),0))));
}
function verdict(p,{demo=false,explore=false,independent=false,minN=30,minGain=5,groupMax=5}={}){
 const total=p?.total||0;
 const gained=p?.gain?.length||0,lost=p?.loss?.length||0;
 const change=total?100*(gained-lost)/total:null;
 const flags=[];
 if(demo)flags.push('Это вымышленное демо: вывод о реальном курсе невозможен.');
 if(explore)flags.push('Вариант выбран после просмотра проверки. Нужна новая выборка.');
 if(!total)flags.push('Нет отложенной выборки.');
 else if(total<minN)flags.push('Проверочных вакансий '+total+', выбранный минимум '+minN+'.');
 if(!independent&&!demo)flags.push('Независимость выборки не подтверждена автором.');
 if(total&&change<minGain)flags.push('Прирост меньше заранее заданных '+minGain+' п. п.');
 const groups=(p?.groups||[]).filter(g=>g.total>0&&100*(g.before-g.after)/g.total>groupMax);
 if(groups.length)flags.push('Падение больше '+groupMax+' п. п. в группах: '+groups.map(g=>g.name).join(', ')+'.');
 const pValue=total?pairedP(gained,lost):null;
 if(total&&pValue>=.05)flags.push('Парный тест не даёт убедительного сигнала при пороге 0,05.');
 let code='pilot';
 if(demo)code='demo';
 else if(explore)code='explore';
 else if(total&&change<0)code='regress';
 else if(flags.length)code='hold';
 return {code,total,gained,lost,change,pValue,flags};
}
function cohortKey(jobs){
 return JSON.stringify(jobs.rows.filter(x=>x.cohort==='check').map(x=>[x.id,x.group,[...x.skills].sort()]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0));
}
function candidateKey(result,slot,plan,fitKey){
 return JSON.stringify([result.budget,result.guard,slot.key,fitKey,plan.map(x=>[x.id,x.hours,x.status,x.teaches,x.requires]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0)]);
}
return {pairedP,verdict,cohortKey,candidateKey};
});
