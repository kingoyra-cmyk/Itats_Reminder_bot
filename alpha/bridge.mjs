import makeSocket, {useMultiFileAuthState, DisconnectReason} from 'baileys';
import qrcode from 'qrcode-terminal';
import pino from 'pino';
import readline from 'node:readline';
const emit = obj => process.stdout.write(JSON.stringify(obj)+'\n');
console.log = console.error;
const privateChat = jid => /^\d+@(s\.whatsapp\.net|lid)$/.test(jid ?? '');
if(process.argv.includes('--check')){
  if(typeof makeSocket!=='function'||!privateChat('123@lid')||privateChat('1@g.us')) throw Error('bridge');
  process.exit(0);
}
const {state,saveCreds}=await useMultiFileAuthState('data/wa');
let socket, ready=false;
function connect(){
  const current=makeSocket({auth:state,logger:pino({level:'silent'}),markOnlineOnConnect:false,syncFullHistory:false});
  socket=current;
  current.ev.on('creds.update',saveCreds);
  current.ev.on('connection.update',({connection,qr,lastDisconnect})=>{
    if(current!==socket)return;
    // Health signal only. QR contents stay on the host.
    if(qr || (connection==='close' && lastDisconnect?.error?.output?.statusCode===DisconnectReason.loggedOut))
      emit({needsPairing:true});
    if(qr)qrcode.generate(qr,{small:true},s=>console.error(s));
    if(connection==='open'){ready=true;emit({ready:true});}
    if(connection==='close'){
      ready=false;emit({ready:false});
      if(lastDisconnect?.error?.output?.statusCode!==DisconnectReason.loggedOut)setTimeout(connect,5000);
      else console.error('WA keluar. Tautkan kembali secara manual.');
    }
  });
  current.ev.on('messages.upsert',({type,messages})=>{
    if(type!=='notify'||current!==socket)return;
    for(const m of messages){
      const addr=m.key.remoteJid;
      const text=m.message?.conversation??m.message?.extendedTextMessage?.text;
      if(!m.key.fromMe&&privateChat(addr)&&(text?.startsWith('/')||text?.trim().toUpperCase()==='STOP')&&m.key.id)
        emit({addr,text,id:m.key.id});
    }
  });
}
connect();
for await (const line of readline.createInterface({input:process.stdin})){
  const {addr,text,id}=JSON.parse(line);
  try{
    if(!ready||!privateChat(addr))throw Error();
    await socket.sendMessage(addr,{text});
    emit({ack:id,ok:true});
  }catch{emit({ack:id,ok:false});}
}
process.exit(0);
