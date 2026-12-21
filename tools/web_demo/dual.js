"use strict";
// PCjs runs the real 8088 COM program. All bytes go through COM1;
// only the DOS client handles and decodes CGA pictures.
const statusEl=document.getElementById("status"),dial=document.getElementById("dial"),hang=document.getElementById("hangup");
const font=document.getElementById("dual-font"),scanlines=document.getElementById("scanlines");
const baudSelector=document.getElementById("dual-baud");
const rates={"300":"1","1200":"3","2400":"4","4800":"5","9600":"6"};
let baud="9600",bootStep=0;
try{const saved=localStorage.getItem("nic-dual-baud");if(Object.hasOwn(rates,saved))baud=saved}catch(e){}
baudSelector.value=baud;
document.getElementById("modem-era").textContent=baudSelector.selectedOptions[0].textContent;
baudSelector.addEventListener("change",()=>{
  if(socket)return;
  try{localStorage.setItem("nic-dual-baud",baudSelector.value)}catch(e){return}
  location.reload();
});
let socket=null,keyboard=null,port=null,call=null,ready=false;
function applyScanlines(){
  document.body.classList.toggle("no-scanlines",!scanlines.checked);
  try{localStorage.setItem("nic-dual-scanlines",String(scanlines.checked))}catch(e){}
}
try{if(localStorage.getItem("nic-dual-scanlines")==="true")scanlines.checked=true}catch(e){}
applyScanlines();scanlines.addEventListener("change",applyScanlines);
font.addEventListener("change",()=>{
  if(socket)return;
  try{localStorage.setItem("nic-dual-font",font.value)}catch(e){return}
  location.reload();
});
function status(s){statusEl.textContent=s}
function focusPC(){document.querySelector(".mono textarea").focus()}
function closeCall(){if(socket){socket.close();socket=null}call=null;hang.disabled=true;dial.disabled=!ready;font.disabled=false;baudSelector.disabled=false}
function establish(){
  try{
    port=Component.getComponentByID("nicpc.com1",false);
    keyboard=Component.getComponentByID("nicpc.keyboard",false);
    if(!port||!keyboard||!port.flags.powered)return setTimeout(establish,300);
    // Wait until the actual DOS program has configured the UART.
    const bus=Component.getComponentByID("nicpc.computer",false)?.bus;
    if(!bus)return setTimeout(establish,300);
    // Boot through the actual DOS program's serial setup menu; the guest
    // writes the UART divisor and line control registers, not the browser.
    const screen=Array.from({length:960},(_,i)=>String.fromCharCode(bus.getByteDirect(0xb0000+i*2))).join("");
    if(bootStep===0&&screen.includes("BIOS COM port")){bootStep++;keyboard.injectKeys("1",160)}
    else if(bootStep===1&&screen.includes("1=300")){bootStep++;keyboard.injectKeys(rates[baud],160)}
    else if(bootStep===2&&screen.includes("Flow: 1=none")){bootStep++;keyboard.injectKeys("1",160)}
    if(!screen.includes("Dial modem"))return setTimeout(establish,300);
    if(port.wDL!==115200/Number(baud)||(port.bLCR&0x3f)!==3)throw new Error("Guest UART speed mismatch");
    // One fictional local dial number, not an Internet-wide host proxy.
    if(!port.addNumber("5550100",{
      connect(send,hangup){
        if(socket)return;
        const url=new URL("/dual-ws",location.href);url.protocol=url.protocol==="https:"?"wss:":"ws:";
        url.searchParams.set("picture","cga");url.searchParams.set("baud",baud);
        const ws=new WebSocket(url);socket=ws;call=hangup;dial.disabled=true;hang.disabled=false;font.disabled=true;baudSelector.disabled=true;ws.binaryType="arraybuffer";
        status("MODEM / DIALING 555-0100");
        ws.onopen=()=>{if(socket===ws)status("CARRIER / "+baud+" bps")};
        ws.onmessage=e=>{
          if(socket!==ws)return;
          if(!(e.data instanceof ArrayBuffer))return;
          if(port.abReceive.length>65536){ws.close();return}send(Array.from(new Uint8Array(e.data)));
        };
        ws.onclose=()=>{if(socket!==ws)return;socket=null;call=null;hang.disabled=true;dial.disabled=false;font.disabled=false;baudSelector.disabled=false;hangup();status("NO CARRIER")};
        ws.onerror=()=>status("MODEM / CONNECTION FAILED");
      },
      receive(data){if(socket?.readyState===WebSocket.OPEN)socket.send(Uint8Array.from(data))},
      disconnect(){closeCall();status("NO CARRIER")}
    }))throw new Error("Modem unavailable");
    ready=true;dial.disabled=false;status("MODEM / READY — "+baud+" bps");
  }catch(e){status("EMU / "+e.message)}
}
window.addEventListener("load",()=>setTimeout(establish,100));
dial.addEventListener("click",()=>{if(ready&&!socket){focusPC();keyboard.injectKeys("atdt5550100\r",160)}});
hang.addEventListener("click",()=>{const end=call;closeCall();if(end)end();status("NO CARRIER");focusPC()});
document.getElementById("reset").addEventListener("click",()=>location.reload());
window.addEventListener("pagehide",closeCall);
