// Baileys-only worker. The backend URL is fixed for this process.
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {randomUUID} from 'node:crypto';
import {setTimeout as sleep} from 'node:timers/promises';

const endpoint=new URL('/hooks/wa',process.env.V2_URL);
const token=process.env.WA_RELAY_SECRET;
if(endpoint.protocol!=='https:' || !token || token.length<32) throw Error('Periksa V2_URL dan WA_RELAY_SECRET');
const bridge=spawn(process.execPath,['bridge.mjs'],{stdio:['pipe','pipe','inherit'],windowsHide:true});
let ready=false, needsPairing=false;
const pending=new Map();
bridge.on('exit',()=>process.exit(1));
async function api(payload){
  const r=await fetch(endpoint,{method:'POST',redirect:'error',signal:AbortSignal.timeout(payload.op==='tick'?45000:20000),
    headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify(payload)});
  if(!r.ok) throw Object.assign(Error(),{status:r.status});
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
  if(m.needsPairing===true){needsPairing=true;ready=false}
  if(m.ready===true)needsPairing=false;
  if('ready' in m){ready=m.ready;console.log(ready?'WA terhubung':'WA terputus');return}
  if(m.ack){pending.get(m.ack)?.(m.ok);return}
  if(m.addr&&m.text&&m.id)chain=chain.then(async()=>{
    const result=await api({op:'command',addr:m.addr,id:m.id,text:m.text});
    if(result.reply)await send(m.addr,result.reply);
  }).catch(()=>console.warn('Perintah WA gagal.'));
});
function reason(e){
  if(e.status)return 'HTTP '+e.status;
  if(e.name==='TimeoutError')return 'waktu tunggu habis';
  if(e instanceof SyntaxError)return 'respons JSON tidak valid';
  return 'gangguan koneksi';
}
async function schedule(){
  while(true){
    const start=Date.now();
    try{await api({op:'tick'});}
    catch(e){console.warn('Monitor tertunda:',reason(e));}
    await sleep(Math.max(1000,60000-(Date.now()-start)));
  }
}
void schedule();
let failures=0;
while(true){
  try{
    const {items}=await api({op:'pull',ready,separateTick:true,relayVersion:2,needsPairing});
    if(items.length){
      const results=[];
      for(const {id,addr,text,attempt} of items)results.push({id,attempt,ok:await send(addr,text)});
      for(let n=0;;n++){
        try{await api({op:'ack',results});break;}
        catch(e){
          if(n>=2||[401,403].includes(e.status))throw e;
          await sleep(1000*2**n);
        }
      }
      failures=0;
      continue;
    }
    failures=0;
  }catch(e){
    failures=Math.min(5,failures+1);
    const delay=[5,10,20,40,60][failures-1];
    console.warn('Relay tertunda:',reason(e),'coba lagi dalam',delay,'detik');
    await sleep(delay*1000);
    continue;
  }
  await sleep(30000);
}
