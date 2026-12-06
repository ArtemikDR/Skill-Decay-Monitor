const topics=new Map([['sql','SQL'],['python','Python'],['pandas','pandas'],['power bi','Power BI'],['statistics','statistics'],['git','Git'],['visualization','data visualization'],['a/b','A/B testing']]);
const hosts=new Map([['ocw.mit.edu','MIT OpenCourseWare'],['learn.mit.edu','MIT Learn'],['open.hpi.de','openHPI'],['imoox.at','iMooX'],['hifis.net','HIFIS'],['learn.hoou.de','HOOU'],['openstax.org','OpenStax'],['openlearn.open.ac.uk','OpenLearn'],['www.open.edu','OpenLearn'],['www.edx.org','edX'],['www.coursera.org','Coursera'],['www.khanacademy.org','Khan Academy']]);
const cache=new Map(),pending=new Map();
const agent='SDM-Srez/1.2 (https://github.com/ArtemikDR/Skill-Decay-Monitor) CourseDiscovery';
const trim=(v,n)=>typeof v==='string'?v.replace(/<[^>]{0,800}>/g,' ').replace(/&(?:nbsp|amp|quot|lt|gt);/g,' ').replace(/\s+/gu,' ').trim().slice(0,n):'';
export function topicOf(raw){
 if(typeof raw!=='string')return null;
 const s=raw.normalize('NFKC').trim().replace(/\s+/gu,' ');
 return s.length>=2&&s.length<=52&&/^[\p{L}\p{N}\s.+#/-]+$/u.test(s)&&!/[.][a-z]{2,}(?:\/|$)/i.test(s)&&s.split(' ').length<=5?s:null;
}
export function normalizeStepik(data){
 if(!Array.isArray(data?.['search-results']))throw Error('format');
 const seen=new Set(),rows=[];
 for(const a of data['search-results'].slice(0,20)){
  const id=a.course,t=trim(a.course_title,145);
  if(a.target_type!=='course'||!Number.isSafeInteger(id)||id<1||!t||seen.has(id))continue;
  seen.add(id);rows.push({id:'stepik-'+id,title:t,url:'https://stepik.org/course/'+id+'/promo',provider:'Stepik',lang:/[а-яё]/i.test(t)?'ru':'',source:'stepik',summary:''});
 }
 return rows.slice(0,12);
}
export function normalizeOer(data){
 if(!Array.isArray(data?.hits?.hits))throw Error('format');
 const seen=new Set(),rows=[];
 for(const { _source:a } of data.hits.hits.slice(0,30)){
  if(!a?.learningResourceType?.some?.(t=>t.id==='https://w3id.org/kim/hcrt/course'))continue;
  const title=trim(a.name,145);
  let u;try{u=new URL(a.id);}catch{continue;}
  if(u.protocol!=='https:'||u.username||u.password||u.port||!title||!hosts.has(u.hostname)||seen.has(u.href))continue;
  seen.add(u.href);rows.push({id:'oer-'+rows.length,title,url:u.href,provider:hosts.get(u.hostname),lang:typeof a.inLanguage?.[0]==='string'?a.inLanguage[0].slice(0,8):'',source:'oersi',summary:trim(a.description,190)});
 }
 return rows.slice(0,12);
}
async function requestJson(fetcher,url,opts={}){
 const response=await fetcher(url,{...opts,headers:{'Accept':'application/json','User-Agent':agent,...opts.headers},signal:AbortSignal.timeout(5200),redirect:'error'});
 if(!response.ok)throw Error('http');
 if(Number(response.headers.get('content-length'))>850000)throw Error('size');
 if(!response.body){return response.json();}
 const reader=response.body.getReader(), chunks=[];let size=0;
 for(;;){
  const {done,value}=await reader.read();if(done)break;
  size+=value.byteLength;if(size>850000){await reader.cancel();throw Error('size');}
  chunks.push(value);
 }
 const bytes=new Uint8Array(size);let offset=0;
 for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
 return JSON.parse(new TextDecoder().decode(bytes));
}
async function enrichStepik(rows,fetcher){
 if(!rows.length)return rows;
 const url=new URL('https://stepik.org/api/courses');
 for(const item of rows)url.searchParams.append('ids[]',item.id.slice(7));
 try{
  const data=await requestJson(fetcher,url.href);
  if(!Array.isArray(data?.courses))return rows;
  const byId=new Map(data.courses.map(x=>['stepik-'+x.id,x]));
  return rows.filter(x=>byId.get(x.id)?.is_public!==false).map(r=>{
   const d=byId.get(r.id);return d?{...r,summary:trim(d.summary,280),matchText:trim(d.summary,550),lang:typeof d.language==='string'?d.language.slice(0,8):r.lang}:r;
  });
 }catch{return rows;}
}
export async function search(topic,fetcher=globalThis.fetch){
 const q=topics.get(topic.toLowerCase())||topic;
 const stepik=new URL('https://stepik.org/api/search-results');stepik.searchParams.set('query',q);stepik.searchParams.set('type','course');
 const oer='https://oersi.org/api/search/oer_data/_search';
 const body={size:30,_source:['name','id','description','inLanguage','learningResourceType'],query:{bool:{must:[{multi_match:{query:q,fields:['name^5','keywords^2','description'],operator:'and'}}],filter:[{term:{'learningResourceType.id':'https://w3id.org/kim/hcrt/course'}}]}}};
 const sources=['stepik','oersi'];
 const got=await Promise.allSettled([requestJson(fetcher,stepik.href).then(normalizeStepik).then(rows=>enrichStepik(rows,fetcher)),requestJson(fetcher,oer,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(normalizeOer)]);
 return {topic,results:got.flatMap(x=>x.status==='fulfilled'?x.value:[]),sources:sources.map((id,i)=>({id,ok:got[i].status==='fulfilled',count:got[i].value?.length||0})),checkedAt:new Date().toISOString()};
}
export async function courseEndpoint(request,fetcher=globalThis.fetch){
 if(request.method!=='GET')return Response.json({error:'GET only'},{status:405,headers:{Allow:'GET'}});
 const topic=topicOf(new URL(request.url).searchParams.get('topic'));
 if(!topic)return Response.json({error:'Введите название навыка или короткую тему.'},{status:400});
 const key=topic.toLowerCase(), hit=cache.get(key);
 if(hit&&Date.now()-hit.time<180000)return Response.json(hit.data);
 if(!pending.has(key)){
  if(pending.size>=6)return Response.json({error:'Несколько поисков уже выполняются. Попробуй позже.'},{status:429});
  pending.set(key,search(topic,fetcher).then(data=>{
   if(data.sources.every(s=>s.ok)){
    if(cache.size>=80)cache.delete(cache.keys().next().value);
    cache.set(key,{data,time:Date.now()});
   }
   return data;
  }).finally(()=>pending.delete(key)));
 }
 const data=await pending.get(key);
 return Response.json(data,{headers:{'Cache-Control':'private, max-age=120','X-Content-Type-Options':'nosniff'}});
}
