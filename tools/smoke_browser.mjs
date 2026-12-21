import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {setTimeout as sleep} from "node:timers/promises";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
// Opt-in live integration smoke; no actual donations or board posts.
const artifacts=process.env.NIC_SMOKE_ARTIFACTS||fs.mkdtempSync(path.join(os.tmpdir(),"nic-smoke-"));
fs.mkdirSync(artifacts,{recursive:true});
const url=process.env.NIC_URL||"https://telnet.wiki.gd/";
const port=Number(process.env.NIC_CDP_PORT||9326),chrome=spawn(process.env.CHROMIUM||"/usr/bin/chromium",["--headless=new","--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--mute-audio","--window-size=1280,950","--remote-debugging-port="+port,"--user-data-dir=/tmp/nic-browser126-"+process.pid,"about:blank"],{stdio:"ignore"});
let ws;
try{
 let tabs;for(let i=0;i<80;i++){try{tabs=await(await fetch("http://127.0.0.1:"+port+"/json/list")).json();if(tabs.length)break;}catch{}await sleep(250)}
 assert.ok(tabs?.length,"browser startup");
 ws=new WebSocket(tabs.find(t=>t.type==="page").webSocketDebuggerUrl);
 await new Promise((resolve,reject)=>{ws.addEventListener("open",resolve,{once:true});ws.addEventListener("error",reject,{once:true})});
 let seq=0;const inflight=new Map();
 ws.addEventListener("message",e=>{const m=JSON.parse(e.data);if(m.id&&inflight.has(m.id)){const f=inflight.get(m.id);inflight.delete(m.id);m.error?f.reject(m.error):f.resolve(m.result)}});
 const cdp=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;inflight.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
 const ev=async expression=>{const r=await cdp("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.text);return r.result.value;};
 async function until(fn,desc,timeout=55000){const t=Date.now();while(Date.now()-t<timeout){const r=await fn();if(r)return r;await sleep(200)}throw new Error(desc+" timed out; screen="+(await screen()).slice(-1700));}
 const screen=()=>ev("document.getElementById('screen')?.textContent||''");
 const match=(re,timeout)=>until(async()=>re.exec(await screen()),re.toString(),timeout);
 const key=async (k,ctrl=false)=>ev("document.getElementById('terminal').dispatchEvent(new KeyboardEvent('keydown',{key:"+JSON.stringify(k)+",ctrlKey:"+ctrl+",bubbles:true,cancelable:true}))");
 const command=async s=>{for(const k of s)await key(k);await key("Enter");};
 await cdp("Page.enable");await cdp("Page.navigate",{url});
 await until(()=>ev("!!document.getElementById('connect')&&typeof routeOutput!=='undefined'"),"page loaded");
 assert.equal(await ev("document.getElementById('baud').value"),"9600");
 assert.equal(await ev("document.getElementById('codec').value"),"robot36");
 assert.equal(await ev("!!document.getElementById('donor-panel')"),false);
 await ev("document.getElementById('connect').click()");
 const m=await match(/Access check:\s*(\d+)\s*([-+])\s*(\d+)\s*=/);
 await command(String(m[2]==="+"?+m[1]+ +m[3]:+m[1]- +m[3]));
 await match(/Wiki>/);await sleep(300);
 // Draft cancellation: no public message created.
 await command(":exchange global");await match(/Compose announcement/);await key("Enter");await match(/Title \(empty cancels\)/);
 await key("[",true);await match(/Compose announcement/);await key("q");await match(/Wiki>/);
 console.log("PASS board draft cancelled via Ctrl+[");
 // No real key is sent to any endpoint; intercept outbound WS messages
 // and confirm visible sample text stays strictly local.
 await ev("window.testSent=[];const oldSend=socket.send.bind(socket);socket.send=x=>{window.testSent.push(x);oldSend(x)}");
 await command(":donate");await match(/KEEP AI RESEARCH ONLINE/);await match(/1000\/day/);await key("Enter");await match(/Paste your dedicated/);
 for(const k of "TEST-LOCAL-ONLY")await key(k);
 await match(/TEST-LOCAL-ONLY/);
 assert.equal(await ev("window.testSent.some(x=>String(x).includes('TEST-LOCAL-ONLY'))"),false);
 assert.equal((await screen()).includes("TEST-LOCAL-ONLY"),true);
 await key("/");await match(/Wiki>/);
 console.log("PASS private contribution mode, no secret forwarded");
 await command(":market NVDA");await match(/NVDA.*NVIDIA/);
 await key("o");await match(/MARKET OBSERVATIONS/);await key("w");await match(/Wiki>/);
 console.log("PASS audit view");
 await command(":pdf https://arxiv.org/pdf/1706.03762");await match(/PDF PAGE 1/);
 await key("i");await match(/PDF page 1 \/ original layout/);
 await key("Enter");
 await until(()=>ev("document.getElementById('status').textContent.includes('receiving picture')"),"PDF transmission start",30000);
 await until(()=>ev("voice?.rx?.row>0"),"PDF voice progress",20000);
 await match(/PDF PAGE 1/);
 assert.doesNotMatch(await screen(),/Page \d+\/\d+ h\/l/);
 await until(()=>ev("document.getElementById('bytes').textContent.includes('COMPLETE')"),"PDF live decode",55000);
 assert.equal(await ev("document.getElementById('save-image').disabled"),false);
 const image=await cdp("Page.captureScreenshot",{format:"png"});fs.writeFileSync(path.join(artifacts,"nic126-desktop.png"),Buffer.from(image.data,"base64"));
 console.log("PASS PDF Enter -> live Robot36 scan -> picture saved-ready");
 await key("w");await match(/Wiki>/);await ev("document.getElementById('disconnect').click()");await sleep(300);
 await cdp("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
 await cdp("Page.reload");await until(()=>ev("!!document.getElementById('connect')&&typeof routeOutput!=='undefined'"),"mobile page");
 assert.equal(await ev("document.querySelector('#size').value"),"40x16");
 assert.equal(await ev("document.documentElement.scrollWidth<=window.innerWidth"),true);
 const mob=await cdp("Page.captureScreenshot",{format:"png"});fs.writeFileSync(path.join(artifacts,"nic126-mobile.png"),Buffer.from(mob.data,"base64"));console.log("PASS narrow mobile layout; screenshots:",artifacts);
}finally{ws?.close();chrome.kill("SIGTERM");}
