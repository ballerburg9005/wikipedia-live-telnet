const test = require("node:test");
const assert = require("node:assert/strict");
const Screen = require("../tools/web_demo/terminal.js");
test("clear, absolute cursor, split escape and low-byte selection updates", () => {
  const s = new Screen(20, 6);
  s.write("0. -> First\r\n1.    Second\r\n\r\nPage 1/1");
  const original = s.text();
  s.write("\x1b[1;"); s.write("4H  \x1b[2;4H->\x1b[4;9H");
  assert.equal(s.cells[0].join("").slice(0, 11), "0.    First");
  assert.equal(s.cells[1].join("").slice(0, 12), "1. -> Second");
  assert.equal(s.cells[3].join(""), original.split("\n")[3]);
  assert.equal(s.x, 8); assert.equal(s.y, 3);
  s.write("\x1b[2J\x1b[Hnew");
  assert.equal(s.text().split("\n")[0].trim(), "new");
  assert.equal(s.text().split("\n")[1].trim(), "");
});
test("CRLF, pending wrap, scrolling and backspace", () => {
  const s = new Screen(5, 3);
  s.write("12345\r\nabcde\r\nfghi");
  assert.equal(s.text(), "12345\nabcde\nfghi ");
  s.write("j!"); assert.equal(s.text(), "abcde\nfghij\n!    ");
  s.write("\b?"); assert.equal(s.text().split("\n")[2], "?    ");
  s.write("\r\x1b[K"); assert.equal(s.text().split("\n")[2], "     ");
});
test("untrusted escape sequences do not render as markup", () => {
  const s = new Screen(30, 3);
  s.write("<script>\x1b]0;fake-title\x07text");
  assert.equal(s.text().split("\n")[0].trim(), "<script>text");
});

const {Robot36Receiver,decodePCX,decodeRobot36Pair}=require("../tools/web_demo/sstv.js");
const {spawnSync}=require("node:child_process");
const path=require("node:path");
// Use the actual Python station transmitter, not a local browser generator.
function wave(noise,split=true){
  const code=`from sstv_tx import encode_rgb
import sys
left=bytes([200,40,50])
right=bytes([35,200,70]) if ${split?"True":"False"} else left
sys.stdout.buffer.write(encode_rgb((left*160+right*160)*240,seed=1234,noise=${noise}))`;
  const result=spawnSync("python3",["-c",code],{env:{...process.env,PYTHONPATH:path.join(__dirname,"../tools")},maxBuffer:3*1024*1024});
  assert.equal(result.status,0,result.stderr?.toString());
  return result.stdout;
}
let clean;
test("station Robot36 signal has correct duration and VIS leader frequency",()=>{
  clean=wave(0);
  assert.equal(clean.length,885840*2);
  const rx=new Robot36Receiver();
  const head=rx.push(clean.subarray(0,4800));
  let crossings=0;
  for(let i=1;i<head.length;i++)if(head[i-1]<0&&head[i]>=0)crossings++;
  assert.ok(crossings>=189&&crossings<=191);
  assert.ok(head.every(Number.isFinite));
  assert.equal(rx.row,0);
});
test("PCX RLE palette decoder",()=>{
  const data=new Uint8Array(128+4+769);
  data.set([10,5,1,8]);data[8]=1;data[65]=1;data[66]=2;
  data.set([1,2],128);data[data.length-769]=12;
  data.set([255,0,0],data.length-768+3);data.set([0,255,0],data.length-768+6);
  assert.deepEqual(Array.from(decodePCX(data).pixels),[255,0,0,255,0,255,0,255]);
});
test("stream receiver demodulates actual incoming PCM only when full scan pairs arrive",()=>{
  const rx=new Robot36Receiver(), decoded=[];
  const onPair=(y,pixels)=>decoded.push([y,pixels]);
  const firstPair=(910+300)*24*2;
  rx.push(clean.subarray(0,firstPair-2),onPair);
  assert.equal(rx.row,0);
  rx.push(clean.subarray(firstPair-2,firstPair),onPair);
  assert.equal(rx.row,2);
  for(let offset=firstPair;offset<clean.length;offset+=9600)rx.push(clean.subarray(offset,offset+9600),onPair);
  assert.equal(rx.complete,true);
  assert.equal(decoded.length,120);
  for(const y of [0,2,100,238]){
    const pixels=decoded[y/2][1];
    // Quantization to the transmitted 16-bit waveform changes at most one unit.
    for(const [x,expected] of [[80,[200,40,50,255]],[240,[35,200,70,255]]]){
      const actual=Array.from(pixels.slice(x*4,x*4+4));
      assert.ok(actual.every((v,i)=>Math.abs(v-expected[i])<=1),actual);
    }
  }
  assert.notDeepEqual(Array.from(decodeRobot36Pair(new Float32Array(885840),0).slice(80*4,80*4+4)),[200,40,50,255]);
});
test("noise affects the transmitted signal and actual demodulated pixels",()=>{
  const noisy=wave(.0015),rx=new Robot36Receiver();
  assert.notDeepEqual(noisy.subarray(100,200),clean.subarray(100,200));
  let decoded;
  rx.push(noisy.subarray(0,(910+300)*24*2),(y,pixels)=>{decoded=pixels;});
  let err=0,max=0;
  for(let i=0;i<decoded.length;i++){
    const expected=(Math.floor(i/4)%320<160?[200,40,50,255]:[35,200,70,255])[i%4];
    const d=Math.abs(decoded[i]-expected);err+=d;max=Math.max(max,d);
  }
  assert.ok(err/decoded.length>0&&err/decoded.length<4);
  assert.ok(max<40);
});
test("receiver refuses partial sample and overflow frames",()=>{
  const rx=new Robot36Receiver();
  assert.throws(()=>rx.push(new Uint8Array(3)));
  assert.throws(()=>rx.push(new Uint8Array(885840*2+2)));
  assert.equal(rx.offset,0);
});
test("Robot24 and Robot72 demodulate their real timed waveform",()=>{
  for(const [mode,w,h,line] of [["Robot24",160,120,200],["Robot72",320,240,300]]){
    const code=`from sstv_tx import encode_rgb
import sys
sys.stdout.buffer.write(encode_rgb(bytes([30,140,220])*(${w}*${h}),mode="${mode}",seed=2,noise=0))`;
    const result=spawnSync("python3",["-c",code],{env:{...process.env,PYTHONPATH:path.join(__dirname,"../tools")},maxBuffer:5*1024*1024});
    assert.equal(result.status,0,result.stderr?.toString());
    const count=Math.round((910+h*line)*24),rx=new Robot36Receiver(24000,count,mode);
    let last;
    for(let i=0;i<result.stdout.length;i+=9600)rx.push(result.stdout.subarray(i,i+9600),(y,p)=>{last=p;});
    assert.ok(rx.complete);assert.equal(rx.row,h);
    assert.ok(Array.from(last.slice(40*4,40*4+4)).every((v,i)=>Math.abs(v-[30,140,220,255][i])<=2));
  }
});

test("CRT is the primary keyboard surface, with no secondary command field",()=>{
  const fs=require("node:fs");
  const html=fs.readFileSync(path.join(__dirname,"../tools/web_demo/index.html"),"utf8");
  assert.doesNotMatch(html,/id="(?:command|line|send)"|Type a command or answer/);
  assert.match(html,/id="terminal-keyboard"[^>]*tabindex="-1"/);
  assert.match(html,/id="terminal"[^>]*tabindex="0"/);
});
test("capture and display preferences remain outside the monitor; board cancellation forwards control",()=>{
  const fs=require("node:fs"),root=path.join(__dirname,"../tools/web_demo");
  const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
  const js=fs.readFileSync(path.join(root,"app.js"),"utf8");
  assert.match(html, /<details class="display-settings">/);
  assert.match(html, /id="save-image"[^>]*disabled/);
  assert.match(js, /event.ctrlKey&&event.key==="\["/);
  assert.match(js, /Draft discarded\./);
  assert.match(js, /transfer===uploadGeneration/);
  assert.match(js, /"nic-screen.txt"/);
});
test("private terminal-only contribution marker survives split chunks and removes OSC bytes",()=>{
  const fs=require("node:fs"),vm=require("node:vm"),root=path.join(__dirname,"../tools/web_demo");
  const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
  const js=fs.readFileSync(path.join(root,"app.js"),"utf8");
  assert.doesNotMatch(html,/id="donor-panel"|id="donor-key"/);
  assert.match(js,/if \(!donation && !voiceBusy/);
  const marker=js.slice(js.indexOf("const donationMarkers="),js.indexOf("function donationLine("));
  const seen=[],writes=[];
  const ctx=vm.createContext({controlTail:"",screen:{write:x=>writes.push(x)},beginDonation:x=>seen.push(x)});
  vm.runInContext(marker,ctx);
  ctx.routeOutput("prompt\x1b]NIC-DO");ctx.routeOutput("NATE:ADD\x07Wiki> ");
  assert.deepEqual(seen,["add"]);assert.equal(writes.join(""),"promptWiki> ");
  ctx.routeOutput("article ]NIC-DONATE:REMOVE");assert.deepEqual(seen,["add"]);
});
test("M1 monochrome raster verifies CRC and preserves black/white bits",()=>{
  const {decodeMono}=require("../tools/web_demo/sstv.js");
  const raw=new Uint8Array(508);raw.set([77,49,0,80,0,50]);raw[8]=128;
  let crc=65535;
  for(let i=0;i<raw.length;i++){if(i===6||i===7)continue;crc^=raw[i]<<8;for(let j=0;j<8;j++)crc=((crc<<1)^((crc&32768)?4129:0))&65535;}
  raw[6]=crc>>8;raw[7]=crc&255;
  const frame=decodeMono(raw);
  assert.equal(frame.width,80);assert.equal(frame.height,50);
  assert.deepEqual(Array.from(frame.pixels.slice(0,8)),[0,0,0,255,255,255,255,255]);
  raw[9]=1;assert.throws(()=>decodeMono(raw),/CRC/);
});

test("GRX/80 boot monitor and numbered text terminal advertise real formats",()=>{
  const fs=require("node:fs");
  const html=fs.readFileSync(path.join(__dirname,"../tools/web_demo/index.html"),"utf8");
  assert.match(html,/RESEARCH TERMINAL \/ 01/);
  assert.match(html,/GRAPHICS TERMINAL \/ 02/);
  assert.match(html,/GRX\/80 MONITOR/);
  assert.match(html,/SSTV\s+R24 R36 R72/);
  assert.match(html,/RASTER WP J-92 GIF PCX/);
  assert.doesNotMatch(html,/NO PICTURE RECEIVED|STANDBY/);
});
test("contribution instructions fit 40x16, visible key remains local, slash cancels",()=>{
  const fs=require("node:fs"),vm=require("node:vm");
  const js=fs.readFileSync(path.join(__dirname,"../tools/web_demo/app.js"),"utf8");
  const Screen=require("../tools/web_demo/terminal.js");
  const d={stage:"intro",action:"add",secret:"",screen:new Screen(40,16)};
  const ctx=vm.createContext({donation:d,schedule(){},focusKeyboard(){},submitDonation(){throw Error("must not submit")}});
  vm.runInContext(js.slice(js.indexOf("function donationLine("),js.indexOf("async function beginDonation("))+js.slice(js.indexOf("function endDonation("),js.indexOf("async function submitDonation(")),ctx);
  ctx.drawDonation();
  const intro=d.screen.text();
  assert.match(intro,/KEEP AI RESEARCH ONLINE/);
  assert.match(intro,/50 free requests\/day/);
  assert.match(intro,/1000\/day/);
  assert.match(intro,/Enter:continue/);
  ctx.donationKey("Enter");
  const sample="sk-or-v1-"+ "a".repeat(64);
  ctx.donationText(sample);
  assert.equal(d.secret,sample);
  assert.match(d.screen.text(),/sk-or-v1-aaaa/);
  ctx.donationKey("/");
  assert.equal(ctx.donation,null);
  assert.equal(d.secret,"");
  assert.match(js,/screen\.text\(\)\.split\("\\n"\)/); // Save text excludes overlay.
});

test("touch-capable Android browsers with a fine pointer still summon the CRT keyboard",()=>{
  const fs=require("node:fs"),vm=require("node:vm");
  const js=fs.readFileSync(path.join(__dirname,"../tools/web_demo/app.js"),"utf8");
  const ctx=vm.createContext({window:{matchMedia:()=>({matches:false})},navigator:{maxTouchPoints:1}});
  vm.runInContext(js.slice(js.indexOf("const softKeyboard ="),js.indexOf("const sentinel =")),ctx);
  assert.equal(vm.runInContext("softKeyboard()",ctx),true);
  ctx.navigator.maxTouchPoints=0;
  assert.equal(vm.runInContext("softKeyboard()",ctx),false);
});

test("local SSTV generates actual decodable Robot24, 36 and 72 PCM",()=>{
  const {Robot36Receiver,encodeLocalSSTV}=require("../tools/web_demo/sstv.js");
  for(const [mode,w,h,line] of [["Robot24",160,120,200],["Robot36",320,240,150],["Robot72",320,240,300]]){
    const rgba=new Uint8ClampedArray(w*h*4);
    for(let i=0;i<rgba.length;i+=4)rgba.set([35,170,75,255],i);
    const pcm=encodeLocalSSTV(rgba,mode,0),samples=(910+h*line)*24;
    assert.equal(pcm.length,samples*2);
    const rx=new Robot36Receiver(24000,samples,mode);
    let last;
    for(let i=0;i<pcm.length;i+=9600)rx.push(pcm.subarray(i,i+9600),(_,p)=>last=p);
    assert.ok(rx.complete);
    assert.ok(Array.from(last.slice(40*4,40*4+4)).every((v,i)=>Math.abs(v-[35,170,75,255][i])<=2));
  }
});

test("low-data profile defaults to WebP and keeps retro SSTV selectable; no fake raster scanlines",()=>{
  const fs=require("node:fs"),vm=require("node:vm"),root=path.join(__dirname,"../tools/web_demo");
  const js=fs.readFileSync(path.join(root,"app.js"),"utf8"),css=fs.readFileSync(path.join(root,"style.css"),"utf8");
  const ctx=vm.createContext({profile:{value:"low"},socket:null,baud:{value:"9600"},codecSelect:{value:"robot36"},modeUI(){},localStorage:{setItem(){}}});
  vm.runInContext(js.slice(js.indexOf("function lowData()"),js.indexOf('profile.addEventListener("change"')),ctx);
  vm.runInContext("updateProfile()",ctx);
  assert.equal(ctx.codecSelect.value,"webp");assert.equal(ctx.baud.value,"0");
  assert.equal(ctx.baud.disabled,false);
  assert.match(js,/baud\.disabled=active;/);
  assert.match(js,/url\.searchParams\.set\("baud",baud\.value\)/);
  ctx.profile.value="retro";vm.runInContext("updateProfile()",ctx);
  assert.equal(ctx.codecSelect.value,"robot36");assert.equal(ctx.baud.value,"9600");
  assert.match(css,/\.receiver:not\(\.retro-graphics\) \.picture-display::after\{display:none\}/);
});

test("graphics boot screen reports receiving immediately, then failure if invalid",()=>{
  const fs=require("node:fs"),vm=require("node:vm");
  const js=fs.readFileSync(path.join(__dirname,"../tools/web_demo/app.js"),"utf8");
  const prompt={textContent:"RX> AWAITING FRAME"},light={classList:{add(){},remove(){}}},bytes={textContent:"0 BYTES"};
  const ctx=vm.createContext({codecSelect:{value:"webp"},pictureReceiving:false,$(id){return id==="rx-prompt"?prompt:light},bytes});
  vm.runInContext(js.slice(js.indexOf("function pictureStart("),js.indexOf("function startVoice(")),ctx);
  ctx.pictureStart({tag:"WEBP",bytes:7000});
  assert.equal(prompt.textContent,"RX> RECEIVING WEBP");
  assert.match(bytes.textContent,/RECEIVING/);
  assert.equal(ctx.pictureReceiving,true);
  ctx.pictureError();
  assert.equal(prompt.textContent,"RX> FRAME ERROR");
  assert.equal(ctx.pictureReceiving,false);
});
