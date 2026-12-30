const professionForm=document.getElementById('search');
window.selectLabProfession = key => {
  if(professionForm.querySelector('[type=submit]').disabled) return;
  const chip=[...document.querySelectorAll('#quick-chips button')].find(b=>b.dataset.prof===key);
  document.getElementById('profession-input').value=chip?.dataset.query || ({python:'Python-разработчик',ds:'Data Scientist',devops:'DevOps-инженер',pm:'Product Manager'})[key] || key;
  if(chip)document.getElementById('region-select').value='113';
  professionForm.requestSubmit();
};
document.querySelectorAll('#quick-chips button').forEach(b=>b.onclick=()=>window.selectLabProfession(b.dataset.prof));
if(document.getElementById('guess-question')){
let deck=[],round=0,points=0,locked=false;
const answers=[...document.querySelectorAll('[data-guess]')];
function startGame(){
  deck=Object.entries(histories).flatMap(([name,h])=>{
    if(!h.years || !h.median_salaries)return [];
    return h.years.slice(1).flatMap((year,i)=>{
      const [a,b]=h.median_salaries.slice(i,i+2);
      return Number.isFinite(a)&&Number.isFinite(b)&&a!==b?[{name,first:h.years[i],year,a,b}]:[];
    });
  });
  for(let i=deck.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[deck[i],deck[j]]=[deck[j],deck[i]];}
  deck=deck.slice(0,5);round=points=0;showRound();
}
function showRound(){
  const r=deck[round];locked=false;
  byId('guess-question').textContent=r?(round+1)+' / '+deck.length+' · '+r.name+'. В '+r.first+' году медиана составила '+fmt(r.a)+' USD. Какой она стала в '+r.year+'?':'Для игры нужны данные двух лет.';
  byId('guess-answer').textContent='';byId('guess-next').hidden=true;
  answers.forEach(b=>b.disabled=!r);
}
answers.forEach(b=>b.onclick=()=>{
  if(locked||!deck[round])return;locked=true;
  const r=deck[round],right=(r.b>r.a)===(b.dataset.guess==='up');
  points+=Number(right);answers.forEach(x=>x.disabled=true);
  byId('guess-answer').textContent=(right?'Верно. ':'В этот раз иначе. ')+r.year+' · '+fmt(r.b)+' USD. Счёт '+points+' / '+(round+1)+'.';
  byId('guess-next').hidden=false;byId('guess-next').textContent=round+1===deck.length?'Сыграть ещё раз':'Следующая пара →';
});
byId('guess-next').onclick=()=>{if(++round===deck.length)startGame();else showRound();};
window.addEventListener('history-ready',startGame);
if(Object.keys(histories).length)startGame();
else byId('guess-question').textContent='Для игры загружается история зарплат.';
}
