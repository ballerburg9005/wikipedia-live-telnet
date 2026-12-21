"use strict";
const $ = id => document.getElementById(id);
const sizeSelect = $("size");
if (window.innerWidth < 570) sizeSelect.value = "40x16";
else if (window.innerWidth < 900) sizeSelect.value = "52x24";
let screen, donation=null, controlTail="";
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
const receiverModes={robot36:"SSTV / VIS AUTO",jpeg:"J-92 / JPEG",gif:"GIF87 / LZW",pcx:"PCX / RLE",mono:"M1 / 1-BIT",none:"DISABLED"};
function modeUI(){
  const codec=codecSelect.value,none=codec==="none";
  receiver.hidden=none;document.querySelector(".station").classList.toggle("no-receiver",none);
  $("format-label").textContent=codecSelect.selectedOptions[0].textContent;$("volume-control").hidden=codec!=="robot36";
  $("rx-mode").textContent="MODE   "+receiverModes[codec];
  $("rx-prompt").textContent=codec==="robot36"?"RX> AWAITING VIS":"RX> AWAITING FRAME";
}
codecSelect.addEventListener("change",modeUI);modeUI();
volume.addEventListener("input",()=>{if(gain)gain.gain.value=Number(volume.value)/100;if(audioContext)audioContext.resume().catch(()=>{});});
let socket = null, imageURL = null, count = 0, paintPending = false;
let uploadPrompt=false,outputTail="",uploading=false,uploadGeneration=0;
const initial = "WIKI TELNET NIC 1.2.11\r\n\r\nReference / research / dispatch / market wire\r\n\r\nConnect to initiate a session.\r\nAnswer the access check. Type at Wiki>.\r\n:help lists the stations.\r\n\r\n";
function newScreen() {
  const [cols, rows] = sizeSelect.value.split("x").map(Number);
  screen = new RnetScreen(cols, rows);
  terminal.style.setProperty("--cols", cols);
  screen.write(initial);
}
newScreen();
function draw() {
  paintPending = false;
  const display=donation?donation.screen:screen;
  output.textContent = display.text();
  cursor.style.setProperty("--row", display.y);
  cursor.style.setProperty("--col", display.x);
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
  generation++; stopAudio(); scan.hidden=true;$("save-image").disabled=true;
  if (imageURL) URL.revokeObjectURL(imageURL);
  imageURL = null; image.removeAttribute("src"); image.hidden = true;
  waiting.hidden = false; bytes.textContent = "0 BYTES"; count = 0; modeUI();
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
  generation++;stopAudio();$("save-image").disabled=true;
  voiceBusy=true;inputEnabled(false);
  setStatus("SSTV / receiving picture - text paused","online");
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
    $("save-image").disabled=!complete;
    bytes.textContent=complete?"#"+count+" · SSTV RX "+v.rx.height+"/"+v.rx.height+" · COMPLETE":"SSTV SIGNAL INCOMPLETE";
    if(queued){screen.write(queued);schedule();}
    if(socket&&socket.readyState===WebSocket.OPEN){
      setStatus("Connected / modem data restored","online");inputEnabled(true);focusKeyboard();
    }
  },Math.ceil((tail+.02)*1000));
}
async function received(blob,codec) {
  if(codecSelect.value==="none"||codec==="robot36"||blob.size<4||blob.size>48000)return;
  const gen=++generation;stopAudio();
  let display=blob;
  try{
    if(codec==="pcx"||codec==="mono"){
      const raw=new Uint8Array(await blob.arrayBuffer());
      const decoded=codec==="mono"?decodeMono(raw):decodePCX(raw);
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
      scan.hidden=true;image.hidden=false;waiting.hidden=true;image.style.backgroundColor=edgeColor(image);$("save-image").disabled=false;
    };
    image.src=imageURL;
  }catch(_){bytes.textContent="FRAME INVALID";}
}
function send(data) {
  if (!donation && !voiceBusy && socket && socket.readyState === WebSocket.OPEN && socket.bufferedAmount < 4096) socket.send(data);
}
$("connect").addEventListener("click", () => {
  if (socket) return;
  uploadPrompt=false;uploading=false;outputTail="";uploadGeneration++;donation=null;controlTail="";
  if(codecSelect.value==="robot36"){try{audioContext=audioContext||new AudioContext();audioContext.resume().catch(()=>{});}catch(_){}}
  screen.reset(); screen.write("Connecting to telnet.wiki.gd...\r\n"); schedule(); resetImage();
  setStatus("Dialing NIC...", "connecting"); online(true);
  const url = new URL("ws", location.href); url.searchParams.set("size", sizeSelect.value); url.searchParams.set("picture",codecSelect.value); url.searchParams.set("baud",baud.value); url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(url); socket = ws; ws.binaryType = "arraybuffer";
  ws.addEventListener("open", () => focusKeyboard());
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
        if(outputTail.includes("Upload complete.")||outputTail.includes("Draft discarded.")){uploadPrompt=false;outputTail="";}
        if(voiceBusy)pendingTerminal=(pendingTerminal+String(data.text)).slice(-262144);
        else{routeOutput(String(data.text));schedule();}
      }
      else if (data.type === "status"&&!voiceBusy) setStatus(String(data.text), data.text.startsWith("Connected") ? "online" : "connecting");
    } catch (_) { /* Invalid control messages never reach the DOM. */ }
  });
  ws.addEventListener("error", () => setStatus("Unable to connect / retry later"));
  ws.addEventListener("close", () => {
    if (socket !== ws) return;
    socket = null; uploadGeneration++;uploading=false;uploadPrompt=false;donation=null;controlTail="";stopAudio();schedule(); online(false); setStatus("Disconnected");
  });
});
sizeSelect.addEventListener("change", () => { newScreen(); fit(); draw(); });
$("disconnect").addEventListener("click", () => { if (socket) socket.close(); });
// The CRT is the only visible input surface. On touch devices an invisible
// textarea within it summons the system keyboard; no second command field.
const softKeyboard = () => window.matchMedia("(pointer: coarse)").matches || navigator.maxTouchPoints > 0;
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
  if(donation){donationText(raw);return;}
  if(raw)send(raw.replace(/\r\n|\r|\n/g,"\r\n").replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g,"").slice(0,768));
}
keyboard.addEventListener("beforeinput",event=>{
  if(event.isComposing)return;
  if(event.inputType==="deleteContentBackward"||event.inputType==="insertLineBreak"||event.inputType==="insertParagraph"){
    if(event.cancelable){
      event.preventDefault();
      if(donation)donationKey(event.inputType==="deleteContentBackward"?"Backspace":"Enter");
      else send(event.inputType==="deleteContentBackward"?"\x7f":"\r\n");
      resetKeyboard();
    }
  }
});
keyboard.addEventListener("input",event=>{
  if(event.isComposing)return;
  if(event.inputType==="deleteContentBackward"){if(donation)donationKey("Backspace");else send("\x7f");resetKeyboard();}
  else flushKeyboard();
});
keyboard.addEventListener("compositionend",flushKeyboard);
const keys = {Enter:"\r\n",Backspace:"\x7f",Tab:"\t",ArrowUp:"\x1b[A",ArrowDown:"\x1b[B",ArrowRight:"\x1b[C",ArrowLeft:"\x1b[D",Escape:"\x1b"};
terminal.addEventListener("keydown", event => {
  if (!socket || socket.readyState !== WebSocket.OPEN || event.metaKey || event.altKey || event.isComposing) return;
  if(event.target===keyboard&&softKeyboard()&&!event.ctrlKey&&
     (["Unidentified","Process","Dead"].includes(event.key)||event.key.length===1))return;
  if(donation){
    if(event.ctrlKey&&event.key.toLowerCase()==="v")return;
    if(event.ctrlKey&&event.key.toLowerCase()==="c"&&String(window.getSelection()))return;
    event.preventDefault();
    donationKey((event.ctrlKey&&["[","c"].includes(event.key.toLowerCase()))?"Escape":event.key);
    return;
  }
  const abort=event.key==="Escape"||(event.ctrlKey&&event.key==="[")||(event.ctrlKey&&event.key.toLowerCase()==="c"&&!String(window.getSelection()));
  if(voiceBusy){event.preventDefault();return;}
  if(abort){event.preventDefault();uploadGeneration++;uploading=false;uploadPrompt=false;send(event.ctrlKey&&event.key.toLowerCase()==="c"?"\x03":"\x1b");return;}
  if(uploading){event.preventDefault();return;}
  let data = keys[event.key];
  if (event.ctrlKey) data = {a:"\x01",e:"\x05",u:"\x15"}[event.key.toLowerCase()];
  else if (!data && event.key.length === 1) data = event.key;
  if (data) { event.preventDefault(); send(data); }
});
terminal.addEventListener("paste", async event => {
  if (!socket) return;event.preventDefault();
  const raw=event.clipboardData.getData("text");
  if(donation){donationText(raw.trim());return;}
  if(uploadPrompt&&!uploading){
    const data=raw.replace(/\s/g,"");
    if(!data||data.length>16000||!/^[A-Za-z0-9+/]+={0,2}$/.test(data)){setStatus("Invalid or oversized base64 picture","online");return;}
    const ws=socket,rate=Number(baud.value);
    uploading=true;
    const transfer=++uploadGeneration;
    const packet=data.match(/.{1,64}/g).join("\r\n")+"\r\n\r\n";
    for(let i=0;i<packet.length&&socket===ws&&transfer===uploadGeneration;i+=512){
      if(ws.readyState!==WebSocket.OPEN)break;
      const chunk=packet.slice(i,i+512);send(chunk);
      await new Promise(resolve=>setTimeout(resolve,Math.max(600,rate?Math.ceil(chunk.length*10000/rate)+40:600)));
    }
    if(transfer===uploadGeneration){uploading=false;uploadPrompt=false;outputTail="";}
    return;
  }
  send(raw.replace(/[\r\n\x00-\x1f\x7f]/g," ").slice(0,768));
});
window.addEventListener("pagehide", () => { if (socket) socket.close(); if (imageURL) URL.revokeObjectURL(imageURL); });

// Optional presentation preferences are local-only; no terminal history is
// persisted. Capture only the current screen or the fully received picture.
const phosphor=$("phosphor"),scanlines=$("scanlines");
try{
  const saved=JSON.parse(localStorage.getItem("nic-display-v1")||"{}");
  if(["green","amber","white"].includes(saved.phosphor))phosphor.value=saved.phosphor;
  if(typeof saved.scanlines==="boolean")scanlines.checked=saved.scanlines;
}catch(_){}
function displaySettings(){
  document.body.dataset.phosphor=phosphor.value;
  document.body.classList.toggle("no-scanlines",!scanlines.checked);
  try{localStorage.setItem("nic-display-v1",JSON.stringify({phosphor:phosphor.value,scanlines:scanlines.checked}));}catch(_){}
}
phosphor.addEventListener("change",displaySettings);scanlines.addEventListener("change",displaySettings);displaySettings();
function downloadBlob(blob,name){
  if(!blob)return;
  const url=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
$("save-screen").addEventListener("click",()=>{
  downloadBlob(new Blob([screen.text().split("\n").map(x=>x.trimEnd()).join("\n")+"\n"],{type:"text/plain;charset=utf-8"}),"nic-screen.txt");
});
$("save-image").addEventListener("click",()=>{
  if(voiceBusy||$("save-image").disabled)return;
  if(!scan.hidden){scan.toBlob(blob=>downloadBlob(blob,"nic-sstv.png"),"image/png");return;}
  if(!image.hidden&&image.complete&&image.naturalWidth){
    const c=document.createElement("canvas");c.width=image.naturalWidth;c.height=image.naturalHeight;
    c.getContext("2d").drawImage(image,0,0);
    c.toBlob(blob=>downloadBlob(blob,"nic-picture.png"),"image/png");
  }
});


// The server's trusted application OSC marker is preserved across byte
// chunks. Retrieved text cannot contain ESC or BEL (Terminal.write cleans it).
const donationMarkers={"\x1b]NIC-DONATE:ADD\x07":"add","\x1b]NIC-DONATE:REMOVE\x07":"revoke"};
function routeOutput(text){
  let pending=controlTail+text;controlTail="";
  for(;;){
    let idx=-1,marker="";
    for(const key of Object.keys(donationMarkers)){
      const at=pending.indexOf(key);
      if(at>=0&&(idx<0||at<idx)){idx=at;marker=key;}
    }
    if(idx<0)break;
    screen.write(pending.slice(0,idx));pending=pending.slice(idx+marker.length);
    beginDonation(donationMarkers[marker]);
  }
  for(let n=Math.min(pending.length,32);n>0;n--){
    if(Object.keys(donationMarkers).some(key=>key.startsWith(pending.slice(-n)))){
      controlTail=pending.slice(-n);pending=pending.slice(0,-n);break;
    }
  }
  screen.write(pending);
}
function donationLine(s,text){
  const words=String(text).split(/\s+/);let line="";
  for(const word of words){
    if(line&&line.length+1+word.length>s.cols-1){s.write(line+"\r\n");line="";}
    if(word.length>=s.cols){if(line){s.write(line+"\r\n");line="";}for(let i=0;i<word.length;i+=s.cols-1)s.write(word.slice(i,i+s.cols-1)+"\r\n");}
    else line+=(line?" ":"")+word;
  }
  if(line)s.write(line+"\r\n");
}
function drawDonation(){
  const d=donation;if(!d)return;
  const s=d.screen;s.reset();
  donationLine(s,"NIC / KEEP AI RESEARCH ONLINE");
  if(d.stage==="checking"){donationLine(s,"Checking contribution service...");}
  else if(d.stage==="intro"){
    donationLine(s,"AI research relies on OpenRouter. Donate unused free requests when our main allowance runs out.");
    donationLine(s,"50 free requests/day; buy $10 credits once for 1000/day (20x, account-wide). Limits may change.");
    donationLine(s,"Dedicated key: openrouter.ai/settings/keys");
    donationLine(s,"Set credit limit $0; count BYOK. Choose expiry or none. Use your own key.");
    donationLine(s,"Enter:continue  q or /:cancel");
  }else if(d.stage==="entry"){
    if(d.action==="add"){
      donationLine(s,"Paste your dedicated $0 key. It is visible only in this HTTPS screen; keep it private.");
      donationLine(s,"Encrypted storage; operator can access it. Revoke at OpenRouter.");
      donationLine(s,d.secret||"[empty]");
    }else{
      donationLine(s,"Paste your private removal receipt.");
      donationLine(s,d.secret.length?("["+d.secret.length+" characters entered]"):"[empty]");
    }
    donationLine(s,"Enter:review  /:cancel");
  }else if(d.stage==="confirm"){
    donationLine(s,d.action==="add"?"Authorize the NIC to use this key for free AI research requests? No paid requests.":"Remove this contribution?");
    donationLine(s,"y:confirm  n/q or /:cancel");
  }else if(d.stage==="pending"){
    donationLine(s,"Verifying with provider. Please wait.");
  }else if(d.stage==="done"){
    donationLine(s,d.message);
    if(d.receipt){donationLine(s,"REMOVAL RECEIPT / save privately");donationLine(s,d.receipt);}
    donationLine(s,"Enter/q or /:back to Wiki");
  }
  schedule();
}
async function beginDonation(action){
  if(location.protocol!=="https:"||donation||!socket)return;
  donation={action,stage:"checking",secret:"",receipt:"",message:"",screen:new RnetScreen(screen.cols,screen.rows)};
  const d=donation;drawDonation();
  try{
    const r=await fetch("donations/status",{cache:"no-store"});
    const info=await r.json();if(d!==donation)return;
    d.stage=info.enabled?(d.action==="add"?"intro":"entry"):"done";
    if(!info.enabled)d.message="Contribution service unavailable.";
  }catch(_){if(d!==donation)return;d.stage="done";d.message="Contribution service unavailable.";}
  drawDonation();
}
function endDonation(){
  if(!donation)return;
  donation.secret="";donation.receipt="";donation=null;schedule();
  focusKeyboard();
}
function donationText(raw){
  const d=donation;if(!d)return;
  if(String(raw).trim()==="/"){donationKey("/");return;}
  if(d.stage!=="entry"){
    if(String(raw).length===1)donationKey(String(raw));
    return;
  }
  d.secret=(d.secret+String(raw).replace(/[^A-Za-z0-9_-]/g,"")).slice(0,d.action==="add"?80:43);
  drawDonation();
}
function donationKey(key){
  const d=donation;if(!d)return;
  if(d.stage==="pending")return;
  if(key==="Escape"||key==="/"){endDonation();return;}
  if(d.stage==="done"){if(key==="Enter"||key.toLowerCase()==="q")endDonation();return;}
  if(d.stage==="intro"){
    if(key==="Enter"){d.stage="entry";drawDonation();}
    else if(["q","n"].includes(key.toLowerCase()))endDonation();
    return;
  }
  if(d.stage==="entry"){
    if(key==="Backspace")d.secret=d.secret.slice(0,-1);
    else if(key==="Enter"){if(d.secret)d.stage="confirm";}
    else if(key.length===1){donationText(key);return;}
    drawDonation();
  }else if(d.stage==="confirm"){
    if(key.toLowerCase()==="y")submitDonation(d);
    else if(["n","q"].includes(key.toLowerCase())||key==="Enter")endDonation();
  }
}
async function submitDonation(d){
  if(d!==donation||d.stage!=="confirm")return;
  d.stage="pending";drawDonation();
  const body=d.action==="add"?{key:d.secret,consent:true}:{receipt:d.secret};
  d.secret="";
  try{
    const response=await fetch("donations/"+d.action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),cache:"no-store"});
    const result=await response.json();
    if(d!==donation)return;
    d.message=String(result.message||"Request completed.").slice(0,300);
    d.receipt=typeof result.receipt==="string"?result.receipt.slice(0,80):"";
  }catch(_){if(d!==donation)return;d.message="Could not complete the request.";}
  if(d===donation){d.stage="done";drawDonation();}
}


