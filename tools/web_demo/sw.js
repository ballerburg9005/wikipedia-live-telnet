"use strict";
// Only the public application shell is cached. No Telnet output, credentials,
// contribution endpoints or WebSocket traffic are stored here.
const CACHE="nic-shell-1.2.21", V="?v=1.2.21";
const SHELL=["./","style.css"+V,"terminal.js"+V,"sstv.js"+V,"app.js"+V,"manifest.webmanifest","nic.svg","nic-192.png","nic-512.png"];
const urls=new Set(SHELL.map(p=>new URL(p,self.registration.scope).href));
self.addEventListener("install",event=>{
  event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting()));
});
self.addEventListener("activate",event=>{
  event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith("nic-shell-")&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));
});
self.addEventListener("fetch",event=>{
  if(event.request.method!=="GET")return;
  const url=event.request.url;
  if(!urls.has(url))return;
  // The versioned shell resources are immutable. For the entry document,
  // revalidate normally and fall back only to the public app when offline.
  if(event.request.mode==="navigate"){
    event.respondWith(fetch(event.request).catch(()=>caches.match(new URL("./",self.registration.scope).href)));
  }else{
    event.respondWith(caches.open(CACHE).then(async cache=>(await cache.match(event.request))||fetch(event.request)));
  }
});
