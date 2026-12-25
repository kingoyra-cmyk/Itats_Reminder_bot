// Baileys-only worker. The backend URL is fixed for this process.
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {randomUUID} from 'node:crypto';
import {setTimeout as sleep} from 'node:timers/promises';

const endpoint=new URL('/hooks/wa',process.env.V2_URL);
const token=process.env.WA_RELAY_SECRET;
if(endpoint.protocol!=='https:' || !token || token.length<32) throw Error('Periksa V2_URL dan WA_RELAY_SECRET');
const bridge=spawn(process.execPath,['bridge.mjs'],{stdio:['pipe','pipe','inherit'],windowsHide:true});
let ready=false;
const pending=new Map();
bridge.on('exit',()=>process.exit(1));
async function api(payload){
  const r=await fetch(endpoint,{method:'POST',redirect:'error',signal:AbortSignal.timeout(20000),
    headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify(payload)});
  if(!r.ok) throw Error('HTTP '+r.status);
  return payload.op==='ack'?r.text():r.json();
}
function send(addr,text){
  if(!ready || !/^\d+@(lid|s\.whatsapp\.net)$/.test(addr))return Promise.resolve(false);
  const id=randomUUID();
  return new Promise(resolve=>{
    const timer=setTimeout(()=>{pending.delete(id); resolve(false)},12000);
    pending.set(id,ok=>{clearTimeout(timer);pending.delete(id);resolve(ok)});
    bridge.stdin.write(JSON.stringify({id,addr,text})+'\n');
  });
}
const lines=createInterface({input:bridge.stdout});
let chain=Promise.resolve();
lines.on('line',line=>{
  let m;
  try {m=JSON.parse(line)}catch{return}
  if('ready' in m){ready=m.ready;console.log(ready?'WA terhubung':'WA terputus');return}
  if(m.ack){pending.get(m.ack)?.(m.ok);return}
  if(m.addr&&m.text&&m.id)chain=chain.then(async()=>{
    const result=await api({op:'command',addr:m.addr,id:m.id,text:m.text});
    if(result.reply)await send(m.addr,result.reply);
  }).catch(()=>console.warn('Perintah WA gagal.'));
});
while(true){
  try{
    const {items}=await api({op:'pull',ready});
    if(items.length){
      const results=[];
      for(const {id,addr,text,attempt} of items)results.push({id,attempt,ok:await send(addr,text)});
      await api({op:'ack',results});
      continue;
    }
  }catch{console.warn('Relay tertunda. Periksa backend dan rahasia relay.')}
  await sleep(30000);
}
