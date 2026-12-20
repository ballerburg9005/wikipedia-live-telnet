#!/usr/bin/env python3
"""Local Telnet picture companion. No dependencies for JPEG reception/display."""
import argparse
import asyncio
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from pathlib import Path
from tempfile import TemporaryDirectory
from picture_receiver import BEGIN, END, MAX_FRAME, decode_frame_bytes, robot36_wav


class FrameFilter:
    """Pass ordinary TCP/Telnet bytes verbatim; remove only complete RNET frames.

    Keep at most a marker suffix during regular traffic. An incomplete or
    oversized frame is released rather than swallowing the terminal forever.
    """
    def __init__(self):
        self.pending=b''
        self.in_frame=False

    def feed(self,data):
        self.pending+=data
        out=[]; pictures=[]
        while self.pending:
            if not self.in_frame:
                start=self.pending.find(BEGIN)
                if start<0:
                    # Preserve the longest partial prefix for the next chunk.
                    keep=next((n for n in range(min(len(BEGIN)-1,len(self.pending)),0,-1) if self.pending.endswith(BEGIN[:n])),0)
                    if keep:out.append(self.pending[:-keep]);self.pending=self.pending[-keep:]
                    else:out.append(self.pending);self.pending=b''
                    break
                out.append(self.pending[:start]);self.pending=self.pending[start:];self.in_frame=True
            # The raw TCP marker has a short single-line header. Reject
            # ordinary text matching BEGIN promptly, without waiting for END.
            newline=self.pending.find(b'\n')
            if newline>=0 and not re.fullmatch(rb'BEGIN RNET-JPEG [0-9]{1,5} [a-f0-9]{64}\r?',self.pending[:newline]):
                out.append(self.pending[:len(BEGIN)]);self.pending=self.pending[len(BEGIN):];self.in_frame=False;continue
            if newline<0 and len(self.pending)>100 and END not in self.pending:
                out.append(self.pending[:len(BEGIN)]);self.pending=self.pending[len(BEGIN):];self.in_frame=False;continue
            end=self.pending.find(END,len(BEGIN))
            # A second opening marker means the earlier transfer was broken.
            restart=self.pending.find(BEGIN,len(BEGIN))
            if restart>=0 and (end<0 or restart<end):
                out.append(self.pending[:restart]);self.pending=self.pending[restart:];continue
            if end<0:
                if len(self.pending)>MAX_FRAME:
                    out.append(self.pending);self.pending=b'';self.in_frame=False
                break
            stop=end+len(END)
            frame,self.pending=self.pending[:stop],self.pending[stop:]
            self.in_frame=False
            try:jpeg=decode_frame_bytes(frame)
            except ValueError:
                # Preserve non-frames (including a webpage quoting protocol
                # syntax) byte-for-byte, instead of hiding normal content.
                out.append(frame);continue
            pictures.append(jpeg)
            out.append(b'[Picture received on companion display]')
        return b''.join(out),pictures

    def flush(self):
        pending,self.pending=self.pending,b''
        self.in_frame=False
        return pending


class PictureStore:
    """Only a latest image and optional audio, held in memory; no filesystem serving."""
    def __init__(self):
        self.lock=threading.Lock()
        self.seq=0;self.jpeg=None;self.wav=None;self.status='Waiting for a picture'

    def new(self,jpeg,want_audio):
        with self.lock:
            self.seq+=1;self.jpeg=jpeg;self.wav=None
            self.status=f'{len(jpeg)} JPEG bytes received'+(' / generating audio' if want_audio else '')
            return self.seq

    def audio(self,seq,wav):
        with self.lock:
            if seq!=self.seq:return
            self.wav=wav
            self.status=f'{len(self.jpeg)} JPEG bytes received / '+('Robot36 ready' if wav else 'Robot36 conversion failed')

    def snapshot(self):
        with self.lock:
            return self.seq,self.jpeg,self.wav,self.status


# Local-only companion monitor. The page never renders remote text, and the
# HTTP server exposes only these fixed routes, not directories or filenames.
MONITOR_HTML=b'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Research Network / Picture receiver</title>
<style>body{background:#101813;color:#b1ffc5;font:16px monospace;margin:0;display:grid;place-items:center;min-height:100vh}main{width:min(92vw,760px);padding:24px}h1{font-size:18px;border-bottom:1px solid #507958;padding-bottom:12px}#screen{aspect-ratio:4/3;background:#080d0a;border:2px solid #507958;display:grid;place-items:center;margin:16px 0}img{max-width:100%;max-height:100%;width:100%;height:100%;object-fit:contain;image-rendering:pixelated}button{background:#163c22;border:1px solid #80c895;color:#b1ffc5;padding:10px;font:inherit}button:disabled{opacity:.4}p{line-height:1.5}small{color:#9db1a3}audio{width:100%}</style><main><h1>RESEARCH NETWORK / PICTURE RECEIVER</h1><div id="screen"><span id="waiting">NO PICTURE RECEIVED</span><img id="picture" alt="Received image" hidden></div><p id="status" role="status">Waiting for a picture</p><button id="play" disabled>Play Robot36 audio</button> <audio id="audio" controls hidden></audio><p><small>At the Wiki prompt, type :pictures companion. Then open an image and press f (or t for tiny). The next verified frame appears here automatically.</small></p></main><script>let seq=-1,ready=false;const picture=document.getElementById('picture'),wait=document.getElementById('waiting'),statusEl=document.getElementById('status'),play=document.getElementById('play'),audio=document.getElementById('audio');async function refresh(){try{const s=await (await fetch('/status',{cache:'no-store'})).json();statusEl.textContent=s.status;if(s.seq!==seq){seq=s.seq;ready=false;audio.pause();audio.hidden=true;if(seq>0){picture.src='/picture.jpg?v='+seq;picture.hidden=false;wait.hidden=true}}if(s.audio&&!ready){audio.src='/robot36.wav?v='+seq;audio.hidden=false;ready=true}play.disabled=!ready}catch(e){statusEl.textContent='Companion connection lost'}}play.onclick=()=>audio.play().catch(()=>{});setInterval(refresh,700);refresh();</script></html>'''


def monitor_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seq,jpeg,wav,status=store.snapshot()
            route=urlsplit(self.path).path
            data=None; mime='text/plain'
            if route=='/':data=MONITOR_HTML;mime='text/html; charset=utf-8'
            elif route=='/status':data=json.dumps({'seq':seq,'status':status,'audio':wav is not None}).encode();mime='application/json'
            elif route=='/picture.jpg' and jpeg:data=jpeg;mime='image/jpeg'
            elif route=='/robot36.wav' and wav:data=wav;mime='audio/wav'
            if data is None:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
        def log_message(self,*args):pass
    return Handler


async def run_proxy(remote,remote_port,listen_port,monitor_port,want_audio):
    store=PictureStore();active=False
    audio_task=None
    audio_pending=None
    httpd=ThreadingHTTPServer(('127.0.0.1',monitor_port),monitor_handler(store))
    threading.Thread(target=httpd.serve_forever,daemon=True).start()

    def make_audio(jpeg):
        with TemporaryDirectory(prefix='rnet-') as tmp:
            target=Path(tmp)/'station.wav';robot36_wav(jpeg,target);return target.read_bytes()

    async def audio_convert():
        nonlocal audio_pending
        while audio_pending:
            jpeg,seq=audio_pending;audio_pending=None
            try:wav=await asyncio.to_thread(make_audio,jpeg)
            except Exception:wav=None
            store.audio(seq,wav)

    async def client(reader,writer):
        nonlocal active,audio_task
        if active:
            writer.write(b'Companion already has a terminal session.\r\n');await writer.drain();writer.close();return
        active=True;upstream=None
        try:
            rr,upstream=await asyncio.wait_for(asyncio.open_connection(remote,remote_port),15)
            filt=FrameFilter()
            # TCP directions remain independent so Telnet IAC negotiation works.
            async def upload():
                while data:=await reader.read(8192):
                    upstream.write(data);await upstream.drain()
            async def download():
                nonlocal audio_task,audio_pending
                while True:
                    try:
                        # A stalled partial frame cannot hold terminal data
                        # indefinitely. Low baud transfers remain supported.
                        data=await asyncio.wait_for(rr.read(8192),90 if filt.in_frame else .5) if filt.pending else await rr.read(8192)
                    except asyncio.TimeoutError:
                        writer.write(filt.flush());await writer.drain();continue
                    if not data:break
                    visible,pictures=filt.feed(data)
                    if visible:writer.write(visible);await writer.drain()
                    for jpeg in pictures:
                        seq=store.new(jpeg,want_audio)
                        if want_audio:
                            # At most one encoding thread; replace queued work
                            # with the latest frame, not an unbounded backlog.
                            audio_pending=(jpeg,seq)
                            if audio_task is None or audio_task.done():audio_task=asyncio.create_task(audio_convert())
                writer.write(filt.flush());await writer.drain()
            tasks=[asyncio.create_task(upload()),asyncio.create_task(download())]
            try:await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in tasks:t.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
        except (OSError,asyncio.TimeoutError):
            writer.write(b'Could not connect to Research Network.\r\n')
            try:await writer.drain()
            except OSError:pass
        finally:
            if upstream:upstream.close()
            writer.close();active=False
    try:
        server=await asyncio.start_server(client,'127.0.0.1',listen_port)
        print(f'Terminal: telnet 127.0.0.1 {listen_port}\nPicture monitor: http://127.0.0.1:{monitor_port}',flush=True)
        async with server:await server.serve_forever()
    finally:httpd.shutdown();httpd.server_close()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--host',default='telnet.wiki.gd');p.add_argument('--port',type=int,default=23);p.add_argument('--listen-port',type=int,default=2323);p.add_argument('--monitor-port',type=int,default=2324);p.add_argument('--robot36',action='store_true',help='Generate optional WAV for a phone/radio decoder (Pillow + pysstv required)');a=p.parse_args()
    if a.robot36:
        try:from pysstv.color import Robot36
        except ImportError:p.error('Install Pillow and pysstv first: python -m pip install Pillow pysstv')
    try:asyncio.run(run_proxy(a.host,a.port,a.listen_port,a.monitor_port,a.robot36))
    except KeyboardInterrupt:pass

if __name__=='__main__':main()
