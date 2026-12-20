"use strict";
const $ = id => document.getElementById(id);
const sizeSelect = $("size");
if (window.innerWidth < 570) sizeSelect.value = "40x16";
else if (window.innerWidth < 900) sizeSelect.value = "52x24";
let screen;
const terminal = $("terminal"), output = $("screen"), cursor = $("cursor");
const keyboard = $("terminal-keyboard"), status = $("status"), lamp = $("lamp");
const image = $("picture"), waiting = $("no-picture"), bytes = $("bytes");
const codecSelect=$("codec"), receiver=document.querySelector(".receiver"), scan=$("scan"), volume=$("volume"), baud=$("baud");
let frameCodec="jpeg", generation=0, audioContext=null, gain=null, voice=null, voiceBusy=false, voiceUnlock=0;
const audioSources=new Set();
let pendingTerminal="";
function stopAudio(){
  if(voiceUnlock)clearTimeout(voiceUnlock);voiceUnlock=0;
  for(const source of audioSources){try{source.stop();source.disconnect();}catch(_){}}
  audioSources.clear();
  if(gain){try{gain.disconnect();}catch(_){}gain=null;}
  voice=null;voiceBusy=false;pendingTerminal="";
}
function modeUI(){const none=codecSelect.value==="none";receiver.hidden=none;document.querySelector(".station").classList.toggle("no-receiver",none);$("format-label").textContent=codecSelect.selectedOptions[0].textContent;$("volume-control").hidden=codecSelect.value!=="robot36";}
codecSelect.addEventListener("change",modeUI);modeUI();
volume.addEventListener("input",()=>{if(gain)gain.gain.value=Number(volume.value)/100;if(audioContext)audioContext.resume().catch(()=>{});});
let socket = null, imageURL = null, count = 0, paintPending = false;
let uploadPrompt=false,outputTail="",uploading=false;
const initial = "WIKI TELNET NIC 1.2.5\r\n\r\nLive Wikipedia / scientific literature / news / markets\r\n\r\nPress CONNECT to open a real Telnet session.\r\nTap/click the terminal to type. Answer the access check, then type a topic or :help.\r\n\r\n";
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
  inputEnabled(active&&!voiceBusy);
}
function inputEnabled(active){
  keyboard.disabled = !active;
  cursor.classList.toggle("active",active);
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
function startVoice(data){
  generation++;stopAudio();
  voiceBusy=true;inputEnabled(false);
  setStatus("SSTV / voice channel - modem paused","online");
  if(imageURL)URL.revokeObjectURL(imageURL);imageURL=null;
  image.removeAttribute("src");image.hidden=true;waiting.hidden=true;scan.hidden=false;
  const ctx=scan.getContext("2d");ctx.fillStyle="#101811";ctx.fillRect(0,0,320,240);
  count++;bytes.textContent="#"+count+" · SSTV RX 0/240";
  $("picture-lamp").classList.add("on");
  try{
    if(data.format!=="s16le")throw new Error("Unknown PCM encoding");
    voice={rx:new Robot36Receiver(data.rate,data.samples,data.mode),ctx,nextAt:0};
    scan.width=voice.rx.width; scan.height=voice.rx.height;ctx.fillStyle="#101811";ctx.fillRect(0,0,scan.width,scan.height);
    $("format-label").textContent=data.mode.replace("Robot","Robot ")+" / SSTV";bytes.textContent="#"+count+" · SSTV RX 0/"+voice.rx.height;
  }catch(_){voice=null;bytes.textContent="SSTV SIGNAL INVALID";}
}
function playPcm(samples,v){
  if(!audioContext||audioContext.state!=="running")return;
  try{
    if(!gain){gain=audioContext.createGain();gain.gain.value=Number(volume.value)/100;gain.connect(audioContext.destination);}
    const buffer=audioContext.createBuffer(1,samples.length,v.rx.rate);buffer.copyToChannel(samples,0);
    const source=audioContext.createBufferSource();source.buffer=buffer;source.connect(gain);audioSources.add(source);
    source.onended=()=>{audioSources.delete(source);try{source.disconnect();}catch(_){}};
    // A small jitter buffer permits unbroken voice playback on normal links.
    const start=v.nextAt?Math.max(v.nextAt,audioContext.currentTime+.015):audioContext.currentTime+.30;
    source.start(start);v.nextAt=start+buffer.duration;
  }catch(_){}
}
function receivePcm(buffer){
  if(!voice)return;
  try{
    const v=voice;
    const samples=v.rx.push(new Uint8Array(buffer),(row,pixels)=>v.ctx.putImageData(new ImageData(pixels,v.rx.width,v.rx.step),0,row));
    playPcm(samples,v);
    bytes.textContent="#"+count+" · SSTV RX "+v.rx.row+"/"+v.rx.height;
  }catch(_){voice=null;bytes.textContent="SSTV SIGNAL INVALID";}
}
function finishVoice(ok){
  if(!voiceBusy)return;
  const v=voice,complete=!!(ok&&v&&v.rx.complete);
  // A receiver may be ~300 ms behind the physical stream. Keep input off
  // until the final scheduled audio actually finishes, not just its upload.
  const tail=v&&audioContext&&audioContext.state==="running"?Math.max(0,v.nextAt-audioContext.currentTime):0;
  const gen=generation;
  voiceUnlock=setTimeout(()=>{
    if(gen!==generation)return;
    const queued=pendingTerminal;
    stopAudio();
    bytes.textContent=complete?"#"+count+" · SSTV RX "+v.rx.height+"/"+v.rx.height+" · COMPLETE":"SSTV SIGNAL INCOMPLETE";
    if(queued){screen.write(queued);schedule();}
    if(socket&&socket.readyState===WebSocket.OPEN){
      setStatus("Connected / modem data restored","online");inputEnabled(true);terminal.focus();
    }
  },Math.ceil((tail+.02)*1000));
}
async function received(blob,codec) {
  if(codecSelect.value==="none"||codec==="robot36"||blob.size<4||blob.size>48000)return;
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
      scan.hidden=true;image.hidden=false;waiting.hidden=true;image.style.backgroundColor=edgeColor(image);
    };
    image.src=imageURL;
  }catch(_){bytes.textContent="FRAME INVALID";}
}
function send(data) {
  if (!voiceBusy && socket && socket.readyState === WebSocket.OPEN && socket.bufferedAmount < 4096) socket.send(data);
}
$("connect").addEventListener("click", () => {
  if (socket) return;
  uploadPrompt=false;uploading=false;outputTail="";
  if(codecSelect.value==="robot36"){try{audioContext=audioContext||new AudioContext();audioContext.resume().catch(()=>{});}catch(_){}}
  screen.reset(); screen.write("Connecting to telnet.wiki.gd...\r\n"); schedule(); resetImage();
  setStatus("Dialing NIC...", "connecting"); online(true);
  const url = new URL("ws", location.href); url.searchParams.set("size", sizeSelect.value); url.searchParams.set("picture",codecSelect.value); url.searchParams.set("baud",baud.value); url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(url); socket = ws; ws.binaryType = "arraybuffer";
  ws.addEventListener("open", () => terminal.focus());
  ws.addEventListener("message", event => {
    if (ws !== socket) return;
    if (event.data instanceof ArrayBuffer) {
      if(voiceBusy)receivePcm(event.data);else received(new Blob([event.data]),frameCodec);
      return;
    }
    try {
      const data = JSON.parse(event.data);
      if(data.type==="picture")frameCodec=data.codec;
      else if(data.type==="sstv_start")startVoice(data);
      else if(data.type==="sstv_end")finishVoice(data.ok);
      else if (data.type === "output") {
        outputTail=(outputTail+String(data.text)).slice(-240);
        if(outputTail.includes("Paste base64 lines"))uploadPrompt=true;
        if(outputTail.includes("Upload complete.")){uploadPrompt=false;outputTail="";}
        if(voiceBusy)pendingTerminal=(pendingTerminal+String(data.text)).slice(-262144);
        else{screen.write(String(data.text));schedule();}
      }
      else if (data.type === "status"&&!voiceBusy) setStatus(String(data.text), data.text.startsWith("Connected") ? "online" : "connecting");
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
// The CRT is the only visible input surface. On touch devices an invisible
// textarea within it summons the system keyboard; no second command field.
const softKeyboard = () => window.matchMedia("(pointer: coarse)").matches;
const sentinel = "\u200b";
function resetKeyboard(){
  keyboard.value=sentinel;
  try {keyboard.setSelectionRange(1,1);}catch(_){}
}
function focusKeyboard(){
  if(!keyboard.disabled&&softKeyboard()) {
    keyboard.focus({preventScroll:true});
    resetKeyboard();
  } else terminal.focus({preventScroll:true});
}
terminal.addEventListener("click",focusKeyboard);
keyboard.addEventListener("focus",resetKeyboard);
function flushKeyboard(){
  if(keyboard.disabled||voiceBusy||uploading){resetKeyboard();return;}
  const raw=keyboard.value.split(sentinel).join("");
  resetKeyboard();
  if(raw)send(raw.replace(/\r\n|\r|\n/g,"\r\n").replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g,"").slice(0,768));
}
keyboard.addEventListener("beforeinput",event=>{
  if(event.isComposing)return;
  if(event.inputType==="deleteContentBackward"||event.inputType==="insertLineBreak"||event.inputType==="insertParagraph"){
    if(event.cancelable){
      event.preventDefault();
      send(event.inputType==="deleteContentBackward"?"\x7f":"\r\n");
      resetKeyboard();
    }
  }
});
keyboard.addEventListener("input",event=>{
  if(event.isComposing)return;
  if(event.inputType==="deleteContentBackward"){send("\x7f");resetKeyboard();}
  else flushKeyboard();
});
keyboard.addEventListener("compositionend",flushKeyboard);
const keys = {Enter:"\r\n",Backspace:"\x7f",Tab:"\t",ArrowUp:"\x1b[A",ArrowDown:"\x1b[B",ArrowRight:"\x1b[C",ArrowLeft:"\x1b[D",Escape:"\x1b"};
terminal.addEventListener("keydown", event => {
  if (!socket || socket.readyState !== WebSocket.OPEN || event.metaKey || event.altKey || event.isComposing) return;
  if(voiceBusy||uploading){event.preventDefault();return;}
  let data = keys[event.key];
  if (event.ctrlKey) data = {a:"\x01",e:"\x05",u:"\x15"}[event.key.toLowerCase()];
  else if (!data && event.key.length === 1) data = event.key;
  if (data) { event.preventDefault(); send(data); }
});
terminal.addEventListener("paste", async event => {
  if (!socket) return;event.preventDefault();
  const raw=event.clipboardData.getData("text");
  if(uploadPrompt&&!uploading){
    const data=raw.replace(/\s/g,"");
    if(!data||data.length>16000||!/^[A-Za-z0-9+/]+={0,2}$/.test(data)){setStatus("Invalid or oversized base64 picture","online");return;}
    const ws=socket,rate=Number(baud.value);
    uploading=true;
    const packet=data.match(/.{1,64}/g).join("\r\n")+"\r\n\r\n";
    for(let i=0;i<packet.length&&socket===ws;i+=512){
      if(ws.readyState!==WebSocket.OPEN)break;
      const chunk=packet.slice(i,i+512);send(chunk);
      await new Promise(resolve=>setTimeout(resolve,Math.max(600,rate?Math.ceil(chunk.length*10000/rate)+40:600)));
    }
    uploading=false;uploadPrompt=false;outputTail="";
    return;
  }
  send(raw.replace(/[\r\n\x00-\x1f\x7f]/g," ").slice(0,768));
});
window.addEventListener("pagehide", () => { if (socket) socket.close(); if (imageURL) URL.revokeObjectURL(imageURL); });

// Credentials travel only through the dedicated HTTPS JSON endpoints.
if (location.protocol === "https:" && $("donor-panel")) {
  async function donorStatus() {
    try {
      const response = await fetch("donations/status", {cache:"no-store"});
      const data = await response.json();
      $("donor-panel").hidden = !data.enabled;
      if (data.enabled) $("donor-status").textContent = data.available_keys + " verified contributions · " + data.remaining + " locally available free requests";
    } catch (_) { $("donor-panel").hidden = true; }
  }
  async function donorPost(endpoint, payload, form) {
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const response = await fetch("donations/"+endpoint, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload), cache:"no-store"});
      const data = await response.json();
      $("donor-message").textContent = data.message + (data.receipt ? " " + data.receipt + " — save privately." : "");
      await donorStatus();
    } catch (_) { $("donor-message").textContent = "Could not complete the request."; }
    finally {button.disabled = false;}
  }
  $("donor-add").addEventListener("submit", event => {
    event.preventDefault();
    const key = $("donor-key").value.trim();
    $("donor-key").value = "";
    const consent = $("donor-consent").checked;
    $("donor-consent").checked = false;
    donorPost("add", {key, consent}, event.currentTarget);
  });
  $("donor-revoke").addEventListener("submit", event => {
    event.preventDefault();
    const receipt = $("donor-receipt").value.trim();
    $("donor-receipt").value = "";
    donorPost("revoke", {receipt}, event.currentTarget);
  });
  donorStatus();
}
