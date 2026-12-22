"use strict";
// Only the phone-number modem service is attached here. No guest keystrokes,
// terminal renderer, screen scraping, login automation or host override.
const statusEl=document.getElementById("status"),baudEl=document.getElementById("baud");
const hangButton=document.getElementById("hangup"),resetButton=document.getElementById("reset");
const speeds=new Set([110,150,300,600,1200,2400,4800,9600,19200]);
let socket=null,endCall=null,port=null,registered=false,started=Date.now();
function status(text){statusEl.textContent=text}
function closeCall(){
  const ws=socket,hang=endCall;
  socket=null;endCall=null;
  hangButton.disabled=true;
  if(ws)ws.close();
  if(hang)hang();
  if(registered)status("READY / NO CARRIER");
}
function guestBaud(){
  return port?.wDL ? Math.round(115200/port.wDL):0;
}
function modemService(){
  return {
    connect(send,hangup){
      if(socket){hangup();return}
      const baud=guestBaud();
      if(!speeds.has(baud)){
        hangup();status("SET COM1 BAUD IN TERMINAL");return;
      }
      const url=new URL("/win1-ws",location.href);
      url.protocol=url.protocol==="https:"?"wss:":"ws:";
      url.searchParams.set("baud",String(baud));
      const ws=new WebSocket(url);socket=ws;endCall=hangup;
      ws.binaryType="arraybuffer";
      hangButton.disabled=false;status("DIALING 555-0100");
      // The emulator announces CONNECT at its normal modem transition.
      // Bytes from the network go into the actual UART's receive queue.
      ws.onopen=()=>{if(socket===ws)status("CARRIER / "+baud+" bps")};
      ws.onmessage=e=>{
        if(socket!==ws||!(e.data instanceof ArrayBuffer))return;
        if(port.getReceiveCount()+e.data.byteLength>65536){closeCall();status("RX OVERRUN / NO CARRIER");return}
        send(Array.from(new Uint8Array(e.data)));
      };
      ws.onclose=()=>{if(socket===ws)closeCall()};
      ws.onerror=()=>{if(socket===ws){closeCall();status("NIC CONNECTION FAILED")}};
    },
    receive(data){if(socket?.readyState===WebSocket.OPEN)socket.send(Uint8Array.from(data))},
    disconnect(){
      // Guest Hayes hang-up or DTR drop: close the network, without issuing
      // a second hang-up call back into the modem during its own teardown.
      const ws=socket;socket=null;endCall=null;hangButton.disabled=true;
      if(ws)ws.close();status("READY / NO CARRIER");
    }
  };
}
function poll(){
  try{
    if(!registered){
      port=typeof Component!=="undefined"?Component.getComponentByID("ibm5160-cga-win101.com1",false):null;
      if(port?.flags.powered){
        if(!port.addNumber("5550100",modemService()))throw Error("COM1 modem unavailable");
        registered=true;status("READY / DIAL 555-0100");
      }else if(Date.now()-started>60000){
        status("ARCHIVE STILL LOADING / TRY RESET IF BOOT FAILS");
      }
    }
    const baud=guestBaud();
    baudEl.textContent=baud&&speeds.has(baud)?baud+" bps":"";
  }catch(e){status("EMU / "+e.message)}
  setTimeout(poll,500);
}
window.addEventListener("load",()=>setTimeout(poll,100));
hangButton.addEventListener("click",closeCall);
resetButton.addEventListener("click",()=>{closeCall();location.reload()});
window.addEventListener("pagehide",closeCall);
