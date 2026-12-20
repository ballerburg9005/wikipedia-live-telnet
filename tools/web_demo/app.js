"use strict";
const $ = id => document.getElementById(id);
const sizeSelect = $("size");
if (window.innerWidth < 570) sizeSelect.value = "40x16";
else if (window.innerWidth < 900) sizeSelect.value = "52x24";
let screen;
const terminal = $("terminal"), output = $("screen"), cursor = $("cursor");
const line = $("line"), status = $("status"), lamp = $("lamp");
const image = $("picture"), waiting = $("no-picture"), bytes = $("bytes");
const codecSelect=$("codec"), receiver=document.querySelector(".receiver"), play=$("play-sstv");
let frameCodec="jpeg", generation=0, audioContext=null, audioSource=null, sstvBuffer=null;
function stopAudio(){if(audioSource){try{audioSource.stop();}catch(_){} audioSource=null;} }
function modeUI(){const none=codecSelect.value==="none";receiver.hidden=none;document.querySelector(".station").classList.toggle("no-receiver",none);$("format-label").textContent=codecSelect.selectedOptions[0].textContent;play.hidden=codecSelect.value!=="robot36";play.disabled=true;}
codecSelect.addEventListener("change",modeUI);modeUI();
let socket = null, imageURL = null, count = 0, paintPending = false;
const initial = "WIKI TELNET NIC 1.0.26\r\n\r\nLive Wikipedia / scientific literature / news / markets\r\n\r\nPress CONNECT to open a real Telnet session.\r\nAnswer the access check, then type a topic or :help.\r\n\r\nPicture demo: Osborne 1 > i > choose image > f or t.\r\nThe separate monitor displays verified picture transfers.";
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
  sizeSelect.disabled = active; codecSelect.disabled=active; $("connect").disabled = active; $("disconnect").disabled = !active;
  line.disabled = !active; $("send").disabled = !active;
  document.querySelectorAll("[data-key]").forEach(button => button.disabled = !active);
  cursor.classList.toggle("active", active);
}
function setStatus(text, mode = "") { status.textContent = text; lamp.className = "lamp " + mode; }
function resetImage() {
  generation++; stopAudio(); sstvBuffer=null; play.disabled=true;
  if (imageURL) URL.revokeObjectURL(imageURL);
  imageURL = null; image.removeAttribute("src"); image.hidden = true;
  waiting.hidden = false; bytes.textContent = "0 BYTES"; count = 0;
  $("picture-lamp").classList.remove("on");
}
function playAudio(){
  if(!sstvBuffer)return;
  try{
    if(!audioContext)audioContext=new AudioContext();
    audioContext.resume().then(()=>{
      if(!sstvBuffer)return;
      stopAudio();
      const buffer=audioContext.createBuffer(1,sstvBuffer.length,24000);
      buffer.copyToChannel(sstvBuffer,0);
      audioSource=audioContext.createBufferSource(); audioSource.buffer=buffer;
      audioSource.connect(audioContext.destination); audioSource.start();
    }).catch(()=>{});
  }catch(_){}
}
play.addEventListener("click",playAudio);
async function received(blob,codec) {
  if(codecSelect.value==="none"||blob.size<4||blob.size>12000)return;
  const gen=++generation;stopAudio();sstvBuffer=null;play.disabled=true;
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
      image.hidden=false;waiting.hidden=true;count++;
      bytes.textContent="#"+count+" · "+blob.size.toLocaleString("en-US")+" BYTES";
      $("picture-lamp").classList.add("on");
      if(codec==="robot36"){
        const c=document.createElement("canvas"); c.width=320;c.height=240;
        const ctx=c.getContext("2d");ctx.fillStyle="black";ctx.fillRect(0,0,320,240);
        const scale=Math.min(320/image.naturalWidth,240/image.naturalHeight);
        const w=image.naturalWidth*scale,h=image.naturalHeight*scale;
        ctx.drawImage(image,(320-w)/2,(240-h)/2,w,h);
        sstvBuffer=robot36Samples(ctx.getImageData(0,0,320,240).data);
        play.hidden=false;play.disabled=false;playAudio();
      }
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
  const url = new URL("ws", location.href); url.searchParams.set("size", sizeSelect.value); url.searchParams.set("picture",codecSelect.value); url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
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
