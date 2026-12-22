"use strict";
// Only the phone-number modem service is attached here. No guest keystrokes,
// terminal renderer, screen scraping, login automation or host override.
// A Microsoft serial mouse reports relative counts, not desktop coordinates.
// Keep fractional movement across events and flush at a stable cadence;
// do not turn each high-frequency browser event into a separate mouse step.
function motionAccumulator(){
  let x=0,y=0;
  return {
    add(dx,dy){if(Number.isFinite(dx)&&Number.isFinite(dy)){x+=dx;y+=dy}},
    drain(){const dx=Math.trunc(x)||0,dy=Math.trunc(y)||0;x-=dx;y-=dy;return [dx,dy]},
    reset(){x=0;y=0}
  };
}
if(typeof module!=="undefined")module.exports={motionAccumulator};
if(typeof document!=="undefined"){
const statusEl=document.getElementById("status"),baudEl=document.getElementById("baud");
const hangButton=document.getElementById("hangup"),resetButton=document.getElementById("reset");
const speeds=new Set([110,150,300,600,1200,2400,4800,9600,19200]);
let socket=null,endCall=null,port=null,registered=false,started=Date.now();
let mouseInstalled=false;
function installMouse(mouse,video){
  const screen=video.inputScreen,notice=document.getElementById("mouse-status");
  if(!screen)return false;
  const movement=motionAccumulator();let last=null,held=new Set(),captureClick=false,fallback=false,pending=false;
  const locked=()=>document.pointerLockElement===screen;
  const reset=()=>{movement.reset();last=null};
  const flush=()=>{const [dx,dy]=movement.drain();if(dx||dy)mouse.moveMouse(dx,dy)};
  const release=()=>{reset();for(const b of held)mouse.clickMouse(b,false);held.clear();captureClick=false;fallback=false;pending=false};
  // The saved Windows archive may contain a previous browser's mouse
  // coordinates. Never use them as the first movement of this session.
  mouse.scale=1;mouse.xMouse=mouse.yMouse=-1;
  mouse.processMouseEvent=function(event,down){
    if(!mouse.isActive()){reset();return;}
    if(down!==undefined){
      if(!locked()&&!fallback){
        if(down&&!pending){
          reset();captureClick=true;pending=true;
          if(!video.notifyPointerActive(true)){pending=false;fallback=true;notice.textContent="Relative mouse / click to operate";}
        }
        if(!down)captureClick=false;
        return;
      }
      if(captureClick){if(!down)captureClick=false;return;}
      flush();mouse.clickMouse(event.button,down);
      if(down)held.add(event.button);else held.delete(event.button);
      return;
    }
    if(locked()){
      movement.add(event.movementX||event.mozMovementX||0,event.movementY||event.mozMovementY||0);
    }else if(fallback){
      const p=[event.clientX,event.clientY];
      if(last)movement.add(p[0]-last[0],p[1]-last[1]);
      last=p;
    }
  };
  document.addEventListener("pointerlockchange",()=>{
    reset();pending=false;
    if(locked())notice.textContent="Mouse captured / Esc releases";
    else{release();notice.textContent="Click screen to capture mouse";}
  });
  document.addEventListener("pointerlockerror",()=>{
    pending=false;fallback=true;reset();notice.textContent="Relative mouse / pointer lock unavailable";
  });
  screen.addEventListener("mouseleave",()=>{last=null;if(!locked()&&fallback){release();notice.textContent="Click screen to capture mouse";}});
  window.addEventListener("blur",()=>{release();notice.textContent="Click screen to capture mouse";});
  function tick(){if(locked()||fallback)flush();requestAnimationFrame(tick)}
  requestAnimationFrame(tick);return true;
}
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
    if(!mouseInstalled&&typeof Component!=="undefined"){
      const mouse=Component.getComponentByID("ibm5160-cga-win101.mouse",false);
      const video=Component.getComponentByID("ibm5160-cga-win101.videoCGA",false);
      if(mouse?.flags.powered&&video?.inputScreen)mouseInstalled=installMouse(mouse,video);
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
}
