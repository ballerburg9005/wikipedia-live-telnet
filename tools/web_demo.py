#!/usr/bin/env python3
"""Same-origin browser Telnet demo and switched Robot36 voice channel.

The listener is loopback-only. Clients can never choose an upstream address.
Use a TLS reverse proxy for public hosting. No traffic or pictures are stored.
"""
import argparse
import asyncio
from collections import Counter, deque
import ipaddress
import sqlite3
import json
import os
import sys
from pathlib import Path
import time

from aiohttp import WSMsgType, web
import telnetlib3
from rnet_proxy import FrameFilter
from sstv_tx import RATE, SAMPLES, sample_count, CHUNK_SAMPLES, encode_frame
from compact_link import CompactLink

# Source checkout and installed Docker image both use the same vault.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'telnet-server'))
sys.path.insert(0, '/app')
import donations

ASSETS = Path(__file__).with_name("web_demo")
MAX_SESSIONS = 4
MAX_PER_IP = 2
SESSION_TIME = 4 * 60 * 60
IDLE_TIME = 45 * 60
PREAUTH_IDLE_TIME = 180
MAX_INPUT = 1024
SETUP = (
    (b"Terminal size", b"80x24\r\n"),
    (b"Terminal type", b"ansi\r\n"),
    (b"Character set", b"ASCII\r\n"),
    (b"Wiki> ", b":pictures companion\r\n"),
)


BAUD_RATES = {0, 300, 1200, 2400, 9600, 19200}

async def paced_chunks(data,baud,*,compact=False):
    """Simulate 8N1 serial framing, including actual printable picture bytes."""
    if not baud:
        yield data
        return
    # Batch compact output into up to 400 ms bursts to reduce per-frame
    # overhead at low baud; retain the same simulated 8N1 byte rate.
    step=max(1,baud//(25 if compact else 100))
    for start in range(0,len(data),step):
        chunk=data[start:start+step]
        await asyncio.sleep(len(chunk)*10/baud)
        yield chunk


async def stream_pcm(ws, pcm, rate=RATE, chunk_samples=CHUNK_SAMPLES):
    """Clock a signed little-endian PCM stream at the analogue sample rate.

    The first small chunk is available for receiver buffering immediately;
    the final carrier transition cannot occur before the full duration.
    """
    if len(pcm) % 2:
        raise ValueError("Invalid PCM byte count")
    clock = asyncio.get_running_loop().time
    start = clock()
    for offset in range(0, len(pcm), 2 * chunk_samples):
        await asyncio.sleep(max(0, start + offset / (2 * rate) - clock()))
        await ws.send_bytes(pcm[offset:offset + 2 * chunk_samples])
    await asyncio.sleep(max(0, start + len(pcm) / (2 * rate) - clock()))


async def transmit_robot36(ws, raster, mode="Robot36"):
    """Switch to the simulated phone voice channel; never send a raster."""
    await ws.send_json({"type": "sstv_start", "rate": RATE, "samples": sample_count(mode),
                        "format": "s16le", "mode": mode})
    try:
        pcm = await asyncio.to_thread(encode_frame, raster) if mode=="Robot36" else await asyncio.to_thread(encode_frame, raster, mode)
        if len(pcm) != 2 * sample_count(mode):
            raise ValueError("Invalid Robot36 signal length")
        await stream_pcm(ws, pcm)
    except (OSError, ValueError):
        await ws.send_json({"type": "sstv_end", "ok": False})
    else:
        await ws.send_json({"type": "sstv_end", "ok": True})


class Setup:
    """Respond only to the expected initial prompts, even across TCP chunks."""

    def __init__(self, cols=80, rows=24, codec="jpeg"):
        command = ":pictures off" if codec=="none" else ":pictures companion"+(" "+codec if codec!="jpeg" else "")
        self.steps = ((SETUP[0][0], f"{cols}x{rows}\r\n".encode()), *SETUP[1:3], (SETUP[3][0],(command+"\r\n").encode()))
        self.graphical_reply=("none" if codec=="none" else "companion "+codec).encode()+b"\r\n"
        self.graphics_negotiated=False
        self.step = 0
        self.pending = b""

    @property
    def done(self):
        return self.step == len(self.steps)

    def feed(self, data):
        if self.done:
            return None
        self.pending = (self.pending + data)[-4096:]
        marker, reply = self.steps[self.step]
        # Configuration prompts terminate in colon-space. The final shell
        # prompt is already complete. Never answer the access question.
        if self.step < 3:
            start = self.pending.find(marker)
            if start < 0 or b"]: " not in self.pending[start:]:
                return None
        else:
            if not self.graphics_negotiated:
                start=self.pending.find(b"Graphics channel")
                if start>=0 and b"]: " in self.pending[start:]:
                    self.graphics_negotiated=True
                    self.pending=b""
                    return self.graphical_reply
            if marker not in self.pending:return None
            if self.graphics_negotiated:reply=b""
        self.step += 1
        self.pending = b""
        return reply


def client_key(request):
    # Only trust forwarding headers on a local reverse-proxy connection.
    peer = request.remote or "unknown"
    try:
        if ipaddress.ip_address(peer).is_loopback:
            peer = request.headers.get("X-Real-IP", peer)
        return str(ipaddress.ip_address(peer))
    except ValueError:
        return "unknown"


class Demo:
    def __init__(self, origins, upstream_port=23):
        self.origins = set(origins)
        self.upstream_port = upstream_port
        self.active = 0
        self.clients = Counter()
        self.donation_attempts = deque(maxlen=32)
        self.compact_sessions = {}
        self.session_tasks = set()
        self.handshakes = 0

    async def assets(self, request):
        name = request.match_info.get("asset", "index.html")
        if name not in ("index.html", "terminal.js", "app.js", "style.css", "sstv.js", "sw.js", "manifest.webmanifest", "nic.svg", "nic-192.png", "nic-512.png"):
            raise web.HTTPNotFound()
        return web.FileResponse(ASSETS / name, headers={
            "Cache-Control": "public, max-age=86400" if request.query.get("v") == "1.2.28" and name in ("terminal.js", "app.js", "style.css", "sstv.js") else "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; worker-src 'self'; manifest-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        })

    def require_lab_assets(self, names):
        if any(not (ASSETS/"dual_assets"/name).is_file() or
               (ASSETS/"dual_assets"/name).stat().st_size==0 for name in names):
            raise web.HTTPServiceUnavailable(text="PC laboratory temporarily unavailable: emulator assets are not installed. Use the regular terminal at / and try again later.")

    async def dual_assets(self, request):
        name=request.match_info.get("asset","dual.html")
        if name=="dual.html" and request.query_string:
            # PCjs interprets some URL parameters as machine overrides. Strip
            # all query parameters (including link tracking) before it boots.
            raise web.HTTPFound(location="/dual")
        if name=="dual.html":
            self.require_lab_assets(("pcx86.js","bios.json","boot-select.img","font-period-1219.json","font-clean-1219.json"))
        if name in ("dual.html","dual.js","dual.css","dual-font.js","dual-render.js"):
            path=ASSETS/name
        elif name in ("pcx86.js","bios.json","font.json","font-1218.json","font-clean-1219.json","font-period-1219.json","oldschool-license.txt","boot.img","boot-select.img","pcjs-license.txt","terminus-license.txt","sources.txt"):
            path=ASSETS/"dual_assets"/name
        else:
            raise web.HTTPNotFound()
        if not path.is_file():raise web.HTTPNotFound(text="DOS laboratory assets not installed.")
        # PCjs 2.32 evaluates its own static component/font definitions.
        # Keep the more permissive CSP isolated from the regular demo.
        return web.FileResponse(path,headers={
            "Cache-Control":"no-cache" if name.endswith((".html",".js",".css")) else "public, max-age=86400",
            "X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'none'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; worker-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        })

    async def win1_assets(self, request):
        name=request.match_info.get("asset","win1.html")
        if name=="win1.html" and request.query_string:
            raise web.HTTPFound(location="/win1")
        if name=="win1.html":
            self.require_lab_assets(("pcx86.js","bios.json"))
        if name not in ("win1.html","win1.js","win1.css"):
            raise web.HTTPNotFound()
        # Browser-only access to the original PCjs archive images. Do not proxy
        # or cache the proprietary software on the NIC server.
        return web.FileResponse(ASSETS/name,headers={
            "Cache-Control":"no-cache","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'none'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; connect-src 'self' https://www.pcjs.org https://harddisks.pcjs.org https://diskettes.pcjs.org; img-src 'self' data: blob:; media-src 'self' blob:; worker-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        })

    async def win1_socket(self, request):
        """Unmodified serial session: there is no Setup or terminal rendering."""
        return await self.serial_socket(request,manual=True)

    async def dual_socket(self, request):
        """Native CGA via UART: all picture decoding happens inside DOS."""
        return await self.serial_socket(request,manual=False)

    async def serial_socket(self, request, manual=False):
        if request.headers.get("Origin") not in self.origins:
            raise web.HTTPForbidden(text="Open the NIC emulator laboratory.")
        key=client_key(request)
        if self.active>=MAX_SESSIONS or self.clients[key]>=MAX_PER_IP:
            raise web.HTTPTooManyRequests(text="NIC busy")
        codec=request.query.get("picture","cga")
        if (manual and set(request.query)-{"baud"}) or (not manual and (codec != "cga" or set(request.query)-{"picture","baud"})):
            raise web.HTTPBadRequest(text="Unsupported serial parameters.")
        selected=request.query.get("baud","1200" if manual else "9600")
        speeds=("110","150","300","600","1200","2400","4800","9600","19200") if manual else ("300","1200","2400","4800","9600")
        if selected not in speeds:
            raise web.HTTPBadRequest(text="Unsupported modem speed.")
        baud=int(selected)
        ws=web.WebSocketResponse(max_msg_size=MAX_INPUT,heartbeat=25,receive_timeout=IDLE_TIME)
        self.active+=1;self.clients[key]+=1
        writer=None;tasks=[]
        try:
            await ws.prepare(request)
            reader,writer=await asyncio.wait_for(telnetlib3.open_connection(
                "127.0.0.1",self.upstream_port,encoding=False,term="UNKNOWN" if manual else "ANSI-NIC-DOS",
                cols=80,rows=24 if manual else 25,connect_minwait=.1,connect_maxwait=2),10)
            setup=None if manual else Setup(80,25,codec)
            last_input=time.monotonic()
            manual_ready=False
            prompt_tail=b""
            async def down():
                nonlocal last_input
                tokens=2048.;previous=time.monotonic()
                while True:
                    remain=last_input+(IDLE_TIME if (manual_ready if manual else setup.step>=3) else PREAUTH_IDLE_TIME)-time.monotonic()
                    if remain<=0:return
                    msg=await asyncio.wait_for(ws.receive(),remain)
                    if msg.type in (WSMsgType.CLOSE,WSMsgType.CLOSED,WSMsgType.CLOSING,WSMsgType.ERROR):return
                    if msg.type!=WSMsgType.BINARY:continue
                    raw=msg.data
                    if not manual and any(c>=127 or (c<32 and c not in (3,8,9,10,13,27)) for c in raw):continue
                    now=time.monotonic();tokens=min(2048.,tokens+(now-previous)*(2048 if manual else 1024));previous=now
                    if len(raw)>tokens:return
                    tokens-=len(raw)
                    if not manual and setup.step<3:continue
                    writer.write(raw);await writer.drain();last_input=time.monotonic()
            async def up():
                nonlocal manual_ready,prompt_tail
                while chunk:=await reader.read(4096):
                    if manual:
                        prompt_tail=(prompt_tail+chunk)[-1024:]
                        if b"Wiki> " in prompt_tail:manual_ready=True
                    else:
                        command=setup.feed(chunk)
                        if command:
                            writer.write(command);await writer.drain()
                    async for part in paced_chunks(chunk,baud):
                        await ws.send_bytes(part)
            tasks=[asyncio.create_task(up()),asyncio.create_task(down())]
            done,_=await asyncio.wait(tasks,timeout=SESSION_TIME,return_when=asyncio.FIRST_COMPLETED)
            for task in done:task.result()
        except (asyncio.TimeoutError,OSError,ConnectionError,ValueError):
            pass
        finally:
            for task in tasks:task.cancel()
            if tasks:await asyncio.gather(*tasks,return_exceptions=True)
            if writer:writer.close()
            if ws.prepared and not ws.closed:await ws.close()
            self.active-=1;self.clients[key]-=1
            if self.clients[key]<=0:del self.clients[key]
        return ws

    def donation_json(self, payload, status=200):
        return web.json_response(payload, status=status, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        })

    async def donation_status(self, request):
        vault = donations.get_vault()
        if vault:
            try: return self.donation_json({"enabled": True, **vault.status()})
            except (OSError, sqlite3.Error): pass
        return self.donation_json({"enabled": False})

    async def donation_post(self, request):
        origin = request.headers.get("Origin", "")
        if origin not in self.origins or not origin.startswith("https://"):
            return self.donation_json({"message": "Use the HTTPS NIC page."}, 403)
        if request.content_type != "application/json":
            return self.donation_json({"message": "Expected JSON."}, 415)
        now = time.monotonic()
        while self.donation_attempts and self.donation_attempts[0][0] < now-3600:
            self.donation_attempts.popleft()
        key = client_key(request)
        if len(self.donation_attempts) >= 16 or sum(1 for t,k in self.donation_attempts if k == key and t > now-600) >= 3:
            return self.donation_json({"message": "Please try again later."}, 429)
        self.donation_attempts.append((now,key))
        vault = donations.get_vault()
        if not vault:
            return self.donation_json({"message": "Donation vault unavailable."}, 503)
        try:
            body = await request.json()
            if not isinstance(body, dict): raise ValueError()
        except (ValueError, TypeError, web.HTTPRequestEntityTooLarge):
            return self.donation_json({"message": "Invalid request."}, 400)
        try:
            if request.path.endswith("/revoke"):
                if not vault.revoke(body.get("receipt")):
                    return self.donation_json({"message": "Receipt was not found. You can also revoke the key at OpenRouter."}, 404)
                return self.donation_json({"message": "Contribution removed."})
            if body.get("consent") is not True:
                return self.donation_json({"message": "Explicit consent is required."}, 400)
            token = body.get("key")
            quota, remaining = await donations.check_key(token)
            receipt = vault.add_verified(token, quota, remaining)
            return self.donation_json({"message": "Contribution verified. Save this removal receipt:", "receipt": receipt})
        except donations.RetryCheck as exc:
            return self.donation_json({"message": str(exc)}, 503)
        except donations.DonationError as exc:
            return self.donation_json({"message": str(exc)}, 400)
        except (OSError, sqlite3.Error, ValueError):
            return self.donation_json({"message": "Donation service temporarily unavailable."}, 503)

    async def socket(self, request):
        if request.headers.get("Origin") not in self.origins:
            raise web.HTTPForbidden(text="Use the browser demo page.")
        sizes = {"80x24": (80, 24), "52x24": (52, 24), "40x16": (40, 16)}
        size = request.query.get("size", "80x24")
        if size not in sizes:
            raise web.HTTPBadRequest(text="Unsupported terminal size")
        cols, rows = sizes[size]
        codec=request.query.get("picture","jpeg")
        if codec not in ("jpeg","webp","gif","pcx","robot36","mono","none"): raise web.HTTPBadRequest(text="Unsupported picture mode")
        try:baud=int(request.query.get("baud","0"))
        except ValueError:raise web.HTTPBadRequest(text="Unsupported baud rate")
        if baud not in BAUD_RATES:raise web.HTTPBadRequest(text="Unsupported baud rate")
        key = client_key(request)
        compact = request.query.get("wire") == "compact"
        ws = web.WebSocketResponse(max_msg_size=MAX_INPUT, heartbeat=25,
                                   receive_timeout=IDLE_TIME)
        if compact:
            if self.handshakes >= 12:
                raise web.HTTPTooManyRequests(text="Too many handshakes")
            self.handshakes += 1
            try:
                await ws.prepare(request)
                message = await asyncio.wait_for(ws.receive(), 8)
            except (asyncio.TimeoutError, OSError):
                if ws.prepared and not ws.closed: await ws.close(code=1008, message=b"Handshake expired")
                return ws
            finally:
                self.handshakes -= 1
            try:
                if message.type != WSMsgType.TEXT:
                    raise ValueError()
                hello = json.loads(message.data)
                if not isinstance(hello, dict):
                    raise ValueError()
                if "resume" in hello:
                    token = hello["resume"]
                    last = hello["seq"]
                    if not isinstance(token, str) or not isinstance(last, int) or isinstance(last, bool):
                        raise ValueError()
                    link = self.compact_sessions.get(token)
                    if not link:
                        raise ValueError()
                    await link.attach(ws, last, resumed=True)
                    return ws
                if hello != {"new": True}:
                    raise ValueError()
                if self.active >= MAX_SESSIONS or self.clients[key] >= MAX_PER_IP:
                    await ws.close(code=1013, message=b"Demo busy")
                    return ws
                link = CompactLink()
                self.compact_sessions[link.token] = link
                self.active += 1
                self.clients[key] += 1
                task = asyncio.create_task(self._session(link, cols, rows, codec, baud, key, True))
                self.session_tasks.add(task)
                task.add_done_callback(self.session_tasks.discard)
                await link.attach(ws, 0)
            except (asyncio.TimeoutError, ValueError, KeyError, TypeError):
                if not ws.closed: await ws.close(code=1008, message=b"Session unavailable")
            return ws
        if self.active >= MAX_SESSIONS or self.clients[key] >= MAX_PER_IP:
            raise web.HTTPTooManyRequests(text="Demo busy; try again later.")
        self.active += 1
        self.clients[key] += 1
        try:
            await ws.prepare(request)
        except BaseException:
            self.active -= 1
            self.clients[key] -= 1
            raise
        return await self._session(ws, cols, rows, codec, baud, key)

    async def _session(self, ws, cols, rows, codec, baud, key, compact=False):
        writer = None
        tasks = []
        try:
            await ws.send_json({"type": "status", "text": "Dialing NIC..."})
            reader, writer = await asyncio.wait_for(telnetlib3.open_connection(
                "127.0.0.1", self.upstream_port, encoding=False,
                term="ANSI-NIC-WEB-LOW" if compact else "ANSI-NIC-WEB", cols=cols, rows=rows,
                connect_minwait=0.1, connect_maxwait=2), 10)
            setup, frames = Setup(cols, rows, codec), FrameFilter(typed=True, notice=b"",drop_invalid=True,announce=True)
            last_input=time.monotonic()
            line_busy=False
            hint=""
            if os.path.isfile(os.environ.get("BOARD_GEO_DB","/data/geo.mmdb")):
                try:
                    sys.path.insert(0,"/app")
                    from board import geo_hint
                    loc=await asyncio.to_thread(geo_hint,key)
                    if loc:hint=loc[0]+(":"+loc[1] if loc[1] else "")
                except (ImportError,OSError):pass
            await ws.send_json({"type": "status", "text": "Connected / answer access check"})

            async def visible_output(data):
                # For Robot36 the backend raster is internal station data.
                # Pace terminal characters only, not the hidden raster.
                async for part in paced_chunks(data, baud if codec=="robot36" else 0, compact=compact):
                    await ws.send_json({"type": "output", "text": part.decode("ascii", "replace")})

            async def upstream():
                nonlocal line_busy, last_input
                while True:
                    chunk = await reader.read(4096)
                    if not chunk:
                        break
                    async for chunk in paced_chunks(chunk, 0 if codec=="robot36" else baud, compact=compact):
                        # Preserve wire order so the next page cannot appear
                        # until the voice transmission has actually finished.
                        for kind, value in frames.feed_events(chunk):
                            if kind=="text":
                                await visible_output(value)
                            elif kind=="picture_start":
                                if codec!="none":
                                    tag,length=value
                                    await ws.send_json({"type":"picture_start","tag":tag,"bytes":length})
                            elif kind=="picture_error":
                                await ws.send_json({"type":"picture_error"})
                            elif codec!="none":
                                fmt,picture=value
                                if fmt=="cga":
                                    from picture_receiver import cga_png
                                    picture=await asyncio.to_thread(cga_png,picture);fmt="png"
                                if fmt in ("robot24","robot36","robot72"):
                                    line_busy=True
                                    try:
                                        mode = "Robot"+fmt[-2:]
                                        if compact:
                                            await ws.send_json({"type":"local_sstv","mode":mode,
                                                                "rate":RATE,"samples":sample_count(mode),
                                                                "format":"s16le"})
                                            await ws.send_bytes(picture)
                                        else:
                                            await transmit_robot36(ws, picture, mode)
                                    finally:
                                        line_busy=False
                                        last_input=time.monotonic()
                                else:
                                    await ws.send_json({"type":"picture","codec":fmt})
                                    await ws.send_bytes(picture)
                        command = setup.feed(chunk)
                        if command is not None:
                            if command:
                                writer.write(command)
                                await writer.drain()
                            if setup.done:
                                if hint and setup.graphics_negotiated:
                                    writer.write((":boardloc "+hint+"\r\n").encode("ascii"));await writer.drain()
                                await ws.send_json({"type": "status", "text": "Connected / session ready"})
                if frames.frame_announced:await ws.send_json({"type":"picture_error"})
                if rest := frames.flush():
                    await visible_output(rest)

            async def downstream():
                tokens = 2048.0
                previous = time.monotonic()
                nonlocal last_input
                # A WebSocket heartbeat/pong is not terminal input. An
                # absolute receive deadline ensures it cannot extend idle
                # sessions indefinitely even when aiohttp handles pongs.
                while True:
                    remaining = last_input + (IDLE_TIME if setup.step>=3 else min(PREAUTH_IDLE_TIME,IDLE_TIME)) - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        msg = await asyncio.wait_for(ws.receive(), remaining)
                    except asyncio.TimeoutError:
                        break
                    if msg.type != WSMsgType.TEXT:
                        if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.CLOSING, WSMsgType.ERROR):
                            break
                        continue
                    raw = msg.data.encode("ascii", "replace")
                    # No Telnet IAC or arbitrary binary. Standard editing
                    # controls and ANSI arrows work through the fixed host.
                    if any(c < 32 and c not in (1, 3, 5, 8, 9, 10, 13, 21, 27) for c in raw):
                        continue
                    now = time.monotonic()
                    tokens = min(2048.0, tokens + (now - previous) * 1024)
                    previous = now
                    if len(raw) > tokens:
                        await ws.close(code=1008, message=b"Input rate exceeded")
                        break
                    tokens -= len(raw)
                    if setup.step < 3 or line_busy:
                        continue
                    async for chunk in paced_chunks(raw,baud):
                        if line_busy:
                            break
                        writer.write(chunk)
                        await writer.drain()
                    last_input = time.monotonic()

            tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
            done, _ = await asyncio.wait(tasks, timeout=SESSION_TIME,
                                         return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (asyncio.TimeoutError, OSError, ConnectionError, ValueError):
            if ws.prepared and not ws.closed and not compact:
                await ws.send_json({"type": "status", "text": "Connection closed or timed out"})
        finally:
            if compact:
                self.compact_sessions.pop(ws.token, None)
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            if writer:
                writer.close()
            if ws.prepared and not ws.closed:
                await ws.close()
            self.active -= 1
            self.clients[key] -= 1
            if self.clients[key] <= 0:
                del self.clients[key]
        return ws

    async def shutdown(self, app):
        for link in list(self.compact_sessions.values()):
            await link.close()
        if self.session_tasks:
            await asyncio.gather(*list(self.session_tasks), return_exceptions=True)

    def app(self):
        app = web.Application(client_max_size=MAX_INPUT)
        app.on_shutdown.append(self.shutdown)
        app.add_routes([web.get("/", self.assets), web.get("/ws", self.socket), web.get("/dual",self.dual_assets),
                        web.get("/dual-ws",self.dual_socket),web.get("/dual-assets/{asset}",self.dual_assets),
                        web.get("/win1",self.win1_assets),web.get("/win1-ws",self.win1_socket),web.get("/win1-assets/{asset}",self.win1_assets),
                        web.get("/donations/status", self.donation_status),
                        web.post("/donations/add", self.donation_post),
                        web.post("/donations/revoke", self.donation_post),
                        web.get("/{asset}", self.assets)])
        return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8786)
    parser.add_argument("--telnet-port", type=int, default=23,
                        help="Fixed local gateway port")
    parser.add_argument("--origin", action="append", default=[],
                        help="Allowed browser origin; repeat for multiple origins")
    args = parser.parse_args()
    allowed = args.origin or [f"http://127.0.0.1:{args.port}",
                              f"http://localhost:{args.port}"]
    web.run_app(Demo(allowed, args.telnet_port).app(), host="127.0.0.1",
                port=args.port, access_log=None)


if __name__ == "__main__":
    main()
