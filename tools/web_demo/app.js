"use strict";
const $ = id => document.getElementById(id);
const sizeSelect = $("size");
if (window.innerWidth < 570) sizeSelect.value = "40x16";
else if (window.innerWidth < 900) sizeSelect.value = "52x24";
let screen;
const terminal = $("terminal"), output = $("screen"), cursor = $("cursor");
const line = $("line"), status = $("status"), lamp = $("lamp");
const image = $("picture"), waiting = $("no-picture"), bytes = $("bytes");
const codecSelect=$("codec"), receiver=document.querySelector(".receiver"), scan=$("scan"), volume=$("volume"), baud=$("baud");
let frameCodec="jpeg", generation=0, audioContext=null, audioSource=null, gain=null, animation=0;
function stopAudio(){
  if(animation)cancelAnimationFrame(animation);animation=0;
  if(audioSource){try{audioSource.stop();audioSource.disconnect();}catch(_){} audioSource=null;}
  if(gain){try{gain.disconnect();}catch(_){}gain=null;}
}
function modeUI(){const none=codecSelect.value==="none";receiver.hidden=none;document.querySelector(".station").classList.toggle("no-receiver",none);$("format-label").textContent=codecSelect.selectedOptions[0].textContent;$("volume-control").hidden=codecSelect.value!=="robot36";}
codecSelect.addEventListener("change",modeUI);modeUI();
volume.addEventListener("input",()=>{if(gain)gain.gain.value=Number(volume.value)/100;if(audioContext)audioContext.resume().catch(()=>{});});
let socket = null, imageURL = null, count = 0, paintPending = false;
const initial = "WIKI TELNET NIC 1.1.1\r\n\r\nLive Wikipedia / scientific literature / news / markets\r\n\r\nPress CONNECT to open a real Telnet session.\r\nAnswer the access check, then type a topic or :help.\r\n\r\n";
function newScreen() {
  const [cols, rows] = sizeSelect.value.split("x").map(Number);
  screen = new RnetScreen(cols, rows);
  terminal.style.setProperty("--cols", cols);
  screen.write(initial);
}
newScreen();
function draw() {
  paintPending = false;
  output.textContent = screen.text();
  cursor.style.setProperty("--row", screen.y);
  cursor.style.setProperty("--col", screen.x);
}
function schedule() { if (!paintPending) { paintPending = true; requestAnimationFrame(draw); } }
function fit() {
  const padding = parseFloat(getComputedStyle(terminal).paddingLeft) + parseFloat(getComputedStyle(terminal).paddingRight);
  const width = terminal.clientWidth - padding;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  ctx.font = "100px " + getComputedStyle(output).fontFamily;
  const char = ctx.measureText("M").width / 100 || .6;
  terminal.style.setProperty("--term-font", Math.min(17, Math.max(4.5, (width - 2) / (screen.cols * char))) + "px");
}
new ResizeObserver(fit).observe(terminal); fit(); draw();
function online(active) {
  sizeSelect.disabled = active; codecSelect.disabled=active; baud.disabled=active; $("connect").disabled = active; $("disconnect").disabled = !active;
  line.disabled = !active; $("send").disabled = !active;
  document.querySelectorAll("[data-key]").forEach(button => button.disabled = !active);
  cursor.classList.toggle("active", active);
}
function setStatus(text, mode = "") { status.textContent = text; lamp.className = "lamp " + mode; }
function resetImage() {
  generation++; stopAudio(); scan.hidden=true;
  if (imageURL) URL.revokeObjectURL(imageURL);
  imageURL = null; image.removeAttribute("src"); image.hidden = true;
  waiting.hidden = false; bytes.textContent = "0 BYTES"; count = 0;
  $("picture-lamp").classList.remove("on");
}
function edgeColor(img){
  const c=document.createElement("canvas");c.width=2;c.height=2;
  const ctx=c.getContext("2d");ctx.drawImage(img,0,0,2,2);
  const a=ctx.getImageData(0,0,2,2).data;
  const rgb=[0,1,2].map(n=>Math.round((a[n]+a[n+4]+a[n+8]+a[n+12])/4));
  return "rgb("+rgb.join(",")+")";
}
function decodeLive(samples,gen,baseLabel){
  const ctx=scan.getContext("2d");
  scan.hidden=false;image.hidden=true;waiting.hidden=true;
  ctx.fillStyle="#101811";ctx.fillRect(0,0,320,240);
  let start=performance.now()/1000, clock=()=>performance.now()/1000;
  let row=0;
  if(audioContext&&audioContext.state==="running"){
    try{
      const buffer=audioContext.createBuffer(1,samples.length,24000);buffer.copyToChannel(samples,0);
      audioSource=audioContext.createBufferSource();audioSource.buffer=buffer;
      gain=audioContext.createGain();gain.gain.value=Number(volume.value)/100;
      audioSource.connect(gain);gain.connect(audioContext.destination);
      start=audioContext.currentTime+.025;clock=()=>audioContext.currentTime;audioSource.start(start);
    }catch(_){}
  }
  function tick(){
    if(gen!==generation)return;
    const elapsed=clock()-start;
    const due=Math.min(240,Math.max(0,2*Math.floor((elapsed-.91)/.3)));
    while(row<due){
      const pixels=decodeRobot36Pair(samples,row);
      ctx.putImageData(new ImageData(pixels,320,2),0,row);row+=2;
    }
    bytes.textContent=baseLabel+" · RX "+row+"/240";
    if(row<240)animation=requestAnimationFrame(tick);
    else{animation=0;bytes.textContent=baseLabel+" · COMPLETE";}
  }
  tick();
}
async function received(blob,codec) {
  if(codecSelect.value==="none"||blob.size<4||blob.size>48000)return;
  const gen=++generation;stopAudio();
  let display=blob;
  try{
    if(codec==="pcx"){
      const decoded=decodePCX(new Uint8Array(await blob.arrayBuffer()));
      const canvas=document.createElement("canvas");canvas.width=decoded.width;canvas.height=decoded.height;
      canvas.getContext("2d").putImageData(new ImageData(decoded.pixels,decoded.width,decoded.height),0,0);
      display=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
      if(!display)return;
    }else display=new Blob([blob],{type:codec==="jpeg"?"image/jpeg":"image/gif"});
    if(gen!==generation)return;
    if(imageURL)URL.revokeObjectURL(imageURL);
    imageURL=URL.createObjectURL(display);
    image.onload=()=>{
      if(gen!==generation)return;
      count++;const label="#"+count+" · "+blob.size.toLocaleString("en-US")+" BYTES";
      bytes.textContent=label;
      $("picture-lamp").classList.add("on");
      if(codec==="robot36"){
        const c=document.createElement("canvas"); c.width=320;c.height=240;
        const ctx=c.getContext("2d");ctx.fillStyle=edgeColor(image);ctx.fillRect(0,0,320,240);
        const scale=Math.min(320/image.naturalWidth,240/image.naturalHeight);
        const w=image.naturalWidth*scale,h=image.naturalHeight*scale;
        ctx.drawImage(image,(320-w)/2,(240-h)/2,w,h);
        const samples=simulateSstvChannel(robot36Samples(ctx.getImageData(0,0,320,240).data));
        decodeLive(samples,gen,label);
      }else{scan.hidden=true;image.hidden=false;waiting.hidden=true;image.style.backgroundColor=edgeColor(image);}
    };
    image.src=imageURL;
  }catch(_){bytes.textContent="FRAME INVALID";}
}
function send(data) {
  if (socket && socket.readyState === WebSocket.OPEN && socket.bufferedAmount < 4096) socket.send(data);
}
$("connect").addEventListener("click", () => {
  if (socket) return;
  if(codecSelect.value==="robot36"){try{audioContext=audioContext||new AudioContext();audioContext.resume().catch(()=>{});}catch(_){}}
  screen.reset(); screen.write("Connecting to telnet.wiki.gd...\r\n"); schedule(); resetImage();
  setStatus("Dialing NIC...", "connecting"); online(true);
  const url = new URL("ws", location.href); url.searchParams.set("size", sizeSelect.value); url.searchParams.set("picture",codecSelect.value); url.searchParams.set("baud",baud.value); url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(url); socket = ws; ws.binaryType = "blob";
  ws.addEventListener("open", () => terminal.focus());
  ws.addEventListener("message", event => {
    if (ws !== socket) return;
    if (event.data instanceof Blob) { received(event.data,frameCodec); return; }
    try {
      const data = JSON.parse(event.data);
      if(data.type==="picture")frameCodec=data.codec;
      if (data.type === "output") { screen.write(String(data.text)); schedule(); }
      if (data.type === "status") setStatus(String(data.text), data.text.startsWith("Connected") ? "online" : "connecting");
    } catch (_) { /* Invalid control messages never reach the DOM. */ }
  });
  ws.addEventListener("error", () => setStatus("Unable to connect / retry later"));
  ws.addEventListener("close", () => {
    if (socket !== ws) return;
    socket = null; stopAudio(); online(false); setStatus("Disconnected / connect to start again");
  });
});
sizeSelect.addEventListener("change", () => { newScreen(); fit(); draw(); });
$("disconnect").addEventListener("click", () => { if (socket) socket.close(); });
$("command").addEventListener("submit", event => {
  event.preventDefault(); if (!line.value) { send("\r\n"); return; }
  send(line.value + "\r\n"); line.value = ""; terminal.focus();
});
const keys = {Enter:"\r\n",Backspace:"\x7f",Tab:"\t",ArrowUp:"\x1b[A",ArrowDown:"\x1b[B",ArrowRight:"\x1b[C",ArrowLeft:"\x1b[D",Escape:"\x1b"};
terminal.addEventListener("keydown", event => {
  if (!socket || socket.readyState !== WebSocket.OPEN || event.metaKey || event.altKey) return;
  let data = keys[event.key];
  if (event.ctrlKey) data = {a:"\x01",e:"\x05",u:"\x15"}[event.key.toLowerCase()];
  else if (!data && event.key.length === 1) data = event.key;
  if (data) { event.preventDefault(); send(data); }
});
terminal.addEventListener("paste", event => {
  if (!socket) return; event.preventDefault();
  send(event.clipboardData.getData("text").replace(/[\r\n\x00-\x1f\x7f]/g," ").slice(0,768));
});
document.querySelectorAll("[data-key]").forEach(button => button.addEventListener("click", () => {
  send(button.dataset.key === "enter" ? "\r\n" : button.dataset.key); terminal.focus();
}));
window.addEventListener("pagehide", () => { if (socket) socket.close(); if (imageURL) URL.revokeObjectURL(imageURL); });
