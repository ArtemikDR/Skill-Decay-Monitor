import http from 'node:http';
import fs from 'node:fs';
import {courseEndpoint} from './course-api.mjs';
const file=process.argv[2]||'SDM-Srez.html';
const html=fs.readFileSync(file,'utf8');
const port=Number(process.env.PORT||8090);
http.createServer(async(req,res)=>{
 try{
  const request=new Request('http://127.0.0.1:'+port+req.url,{method:req.method});
  const p=new URL(request.url).pathname;
  const r=p==='/api/courses'?await courseEndpoint(request):p==='/'?new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8'}}):new Response('Not found',{status:404});
  res.writeHead(r.status,Object.fromEntries(r.headers));res.end(Buffer.from(await r.arrayBuffer()));
 }catch{res.writeHead(500);res.end('Search temporarily unavailable');}
}).listen(port,'127.0.0.1',()=>console.log('Срез: http://127.0.0.1:'+port));
