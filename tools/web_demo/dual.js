"use strict";
// PCjs runs the real 8088 COM program. Native mode sends every byte to
// COM1; optional enhanced mode consumes verified picture packets only.
const statusEl=document.getElementById("status"),dial=document.getElementById("dial"),hang=document.getElementById("hangup");
const mode=document.getElementById("dual-picture-mode"),scanlines=document.getElementById("scanlines");
const enhanced=document.getElementById("enhanced-screen"),image=document.getElementById("enhanced-image"),pictureStatus=document.getElementById("enhanced-status");
let socket=null,keyboard=null,port=null,call=null,ready=false,awaitingPicture=null,imageURL=null;
function resetPicture(){
  awaitingPicture=null;if(imageURL){URL.revokeObjectURL(imageURL);imageURL=null}
  image.removeAttribute("src");image.hidden=true;pictureStatus.textContent="GRAPHICS RECEIVER / STANDBY";
}
function applyMode(){
  const hd=mode.value==="webp";document.querySelector(".color").classList.toggle("enhanced",hd);
  enhanced.hidden=!hd;document.getElementById("display-mode").textContent=hd?"WEBP · HIGH COLOR":"CGA · RGBI";
  resetPicture();try{localStorage.setItem("nic-dual-graphics",mode.value)}catch(e){}
}
function applyScanlines(){
  document.body.classList.toggle("no-scanlines",!scanlines.checked);
  try{localStorage.setItem("nic-dual-scanlines",String(scanlines.checked))}catch(e){}
}
try{if(localStorage.getItem("nic-dual-graphics")==="webp")mode.value="webp";
  if(localStorage.getItem("nic-dual-scanlines")==="true")scanlines.checked=true}catch(e){}
applyMode();applyScanlines();mode.addEventListener("change",applyMode);scanlines.addEventListener("change",applyScanlines);
// Keep the actual MDA bitmap on a device-pixel grid. Its logical
// 720x350 size includes the blank ninth column and 14-row font cells.
// Never stretch individual glyph rows to fit a 4:3 CSS rectangle.
const monoScreen=document.querySelector(".mono .screen");
function layoutMDA(){
  const rect=monoScreen.getBoundingClientRect(),dpr=window.devicePixelRatio||1;
  const availW=Math.floor(rect.width*dpr*.94),availH=Math.floor(rect.height*dpr*.88);
  const integer=Math.floor(Math.min(availW/720,availH/350));
  const scale=integer>=1?integer:Math.min(availW/720,availH/350);
  if(scale<=0)return;
  const w=Math.round(720*scale),h=Math.round(350*scale);
  const left=(Math.round(rect.left*dpr+(rect.width*dpr-w)/2)-rect.left*dpr)/dpr;
  const top=(Math.round(rect.top*dpr+(rect.height*dpr-h)/2)-rect.top*dpr)/dpr;
  for(const [key,value] of Object.entries({left,top,width:w/dpr,height:h/dpr}))monoScreen.style.setProperty("--mda-"+key,value+"px");
  monoScreen.dataset.pixelScale=String(scale);
}
new ResizeObserver(layoutMDA).observe(monoScreen);
window.addEventListener("resize",layoutMDA);layoutMDA();
function status(s){statusEl.textContent=s}
function focusPC(){document.querySelector(".mono textarea").focus()}
function closeCall(){if(socket){socket.close();socket=null}call=null;hang.disabled=true;dial.disabled=!ready;mode.disabled=false;awaitingPicture=null}
function establish(){
  try{
    port=Component.getComponentByID("nicpc.com1",false);
    keyboard=Component.getComponentByID("nicpc.keyboard",false);
    if(!port||!keyboard||!port.flags.powered)return setTimeout(establish,300);
    // Wait until the actual DOS program has configured the UART.
    const bus=Component.getComponentByID("nicpc.computer",false)?.bus;
    if(!bus||!Array.from({length:400},(_,i)=>String.fromCharCode(bus.getByteDirect(0xb0000+i*2))).join("").includes("Dial modem"))return setTimeout(establish,300);
    // One fictional local dial number, not an Internet-wide host proxy.
    if(!port.addNumber("5550100",{
      connect(send,hangup){
        if(socket)return;
        const url=new URL("/dual-ws",location.href);url.protocol=url.protocol==="https:"?"wss:":"ws:";
        const hd=mode.value==="webp";url.searchParams.set("picture",hd?"webp":"cga");
        const ws=new WebSocket(url);socket=ws;call=hangup;dial.disabled=true;hang.disabled=false;mode.disabled=true;ws.binaryType="arraybuffer";
        if(hd)resetPicture();
        status("MODEM / DIALING 555-0100");
        ws.onopen=()=>{if(socket===ws)status("CARRIER / 9600 bps")};
        ws.onmessage=e=>{
          if(socket!==ws)return;
          if(hd&&typeof e.data==="string"){
            let m;try{m=JSON.parse(e.data)}catch(err){return}
            if(m.type==="picture_start"){awaitingPicture=null;pictureStatus.textContent="RECEIVING "+m.tag+" / "+m.bytes+" BYTES"}
            else if(m.type==="picture"&&["webp","jpeg","gif"].includes(m.codec))awaitingPicture=m.codec;
            else if(m.type==="picture_error"){awaitingPicture=null;pictureStatus.textContent="PICTURE ERROR — RETRY"}
            return;
          }
          if(!(e.data instanceof ArrayBuffer))return;
          if(hd&&awaitingPicture){
            const fmt=awaitingPicture;awaitingPicture=null;
            if(imageURL)URL.revokeObjectURL(imageURL);
            imageURL=URL.createObjectURL(new Blob([e.data],{type:"image/"+fmt}));
            image.onload=()=>{image.hidden=false;pictureStatus.textContent=""};
            image.onerror=()=>{pictureStatus.textContent="PICTURE ERROR — RETRY"};
            image.src=imageURL;return;
          }
          if(port.abReceive.length>65536){ws.close();return}send(Array.from(new Uint8Array(e.data)));
        };
        ws.onclose=()=>{if(socket!==ws)return;socket=null;call=null;hang.disabled=true;dial.disabled=false;mode.disabled=false;awaitingPicture=null;hangup();status("NO CARRIER")};
        ws.onerror=()=>status("MODEM / CONNECTION FAILED");
      },
      receive(data){if(socket?.readyState===WebSocket.OPEN)socket.send(Uint8Array.from(data))},
      disconnect(){closeCall();status("NO CARRIER")}
    }))throw new Error("Modem unavailable");
    ready=true;dial.disabled=false;status("MODEM / READY — 9600 bps");
  }catch(e){status("EMU / "+e.message)}
}
window.addEventListener("load",()=>setTimeout(establish,100));
dial.addEventListener("click",()=>{if(ready&&!socket){focusPC();keyboard.injectKeys("atdt5550100\r",160)}});
hang.addEventListener("click",()=>{const end=call;closeCall();if(end)end();status("NO CARRIER");focusPC()});
document.getElementById("reset").addEventListener("click",()=>location.reload());
window.addEventListener("pagehide",closeCall);
