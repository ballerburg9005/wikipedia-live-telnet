"""Low-data transport: real WebSocket + Telnet, compact frames, bounded replay."""
import asyncio
import base64
import hashlib
import json
import sys
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import telnetlib3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from web_demo import Demo, paced_chunks
from compact_link import CompactLink


class CompactTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_compact_reconnect_and_locally_decoded_raster(self):
        origin = {"Origin": "http://test.local"}
        buf = BytesIO()
        Image.new("RGB", (160, 120), (180, 34, 55)).save(buf, "GIF")
        raster = buf.getvalue()
        frame = (b"BEGIN RNET-R36 "+str(len(raster)).encode()+b" "+
                 hashlib.sha256(raster).hexdigest().encode()+b"\r\n"+
                 base64.b64encode(raster)+b"\r\nEND RNET-R36")
        commands = []
        disconnected = asyncio.Event()
        async def line(reader):
            value = b""
            while (c := await reader.read(1)):
                value += c
                if c == b"\n": break
            return value
        async def shell(reader, writer):
            try:
                for prompt in (b"Terminal size [80x24]: ", b"Terminal type [ansi]: ",
                               b"Character set [ASCII]: ", b"Access check: 2 + 3 = ",
                               b"Wiki> "):
                    writer.write(prompt); await writer.drain(); await line(reader)
                writer.write(b"Wiki> "); await writer.drain()
                commands.append(await line(reader))
                writer.write(b"Article body\r\n"); await writer.drain()
                await disconnected.wait()
                writer.write(b"While offline\r\n"+frame+b"\r\nPage 2/13 h/l"); await writer.drain()
                commands.append(await line(reader))
            finally:
                writer.close()
        gateway = await telnetlib3.create_server(host="127.0.0.1", port=0, shell=shell,
                                                 encoding=False, connect_maxwait=.3)
        port = gateway.sockets[0].getsockname()[1]
        demo = Demo(["http://test.local"], port)
        try:
            async with TestClient(TestServer(demo.app())) as client:
                async def start(hello):
                    ws = await client.ws_connect("/ws?size=40x16&picture=robot36&wire=compact&baud=9600",headers=origin)
                    await ws.send_json(hello)
                    first = await asyncio.wait_for(ws.receive_json(),3)
                    return ws, first
                async def frame_from(ws):
                    msg = await asyncio.wait_for(ws.receive(),5)
                    self.assertEqual(msg.type,WSMsgType.BINARY)
                    seq = int.from_bytes(msg.data[1:5],"big")
                    return seq, msg.data[:1], msg.data[5:]
                ws,hello=await start({"new":True})
                token=hello["token"]
                last=0; shown=b""; answered=False; issued=False
                while b"Article body" not in shown:
                    seq,kind,raw=await frame_from(ws)
                    self.assertEqual(seq,last+1); last=seq
                    if kind==b"T":
                        shown+=raw
                        if not answered and b"Access check:" in shown:
                            answered=True; await ws.send_str("5\r\n")
                        if not issued and shown.count(b"Wiki> ")>=2:
                            issued=True; await ws.send_str("article\r\n")
                # Only one acknowledgement and then lose the connection.
                await ws.send_bytes(b"A"+last.to_bytes(4,"big"))
                await ws.close()
                for _ in range(50):
                    if demo.compact_sessions[token].ws is None:break
                    await asyncio.sleep(.01)
                self.assertIsNone(demo.compact_sessions[token].ws)
                disconnected.set()
                await asyncio.sleep(.05)
                self.assertEqual(demo.active,1)
                resume,hello2=await start({"resume":token,"seq":last})
                self.assertEqual(hello2["type"],"resumed")
                seen=[]; got_raster=None; payload=0
                while not any(b"Page 2/13" in data for kind,data in seen):
                    seq,kind,data=await frame_from(resume)
                    self.assertEqual(seq,last+1);last=seq
                    payload+=len(data)+5;seen.append((kind,data))
                    if kind==b"P":got_raster=data
                self.assertEqual(got_raster,raster)
                event_types=[json.loads(data)["type"] if kind==b"J" else kind for kind,data in seen]
                self.assertLess(event_types.index("picture_start"),event_types.index(b"P"))
                self.assertTrue(any(kind==b"T" and b"While offline" in data for kind,data in seen))
                self.assertTrue(any(kind==b"J" and json.loads(data)["type"]=="local_sstv" for kind,data in seen))
                self.assertLess(payload,len(raster)+500)
                await resume.send_str("next\r\n")
                await asyncio.sleep(.2)
                self.assertEqual(commands,[b"article\r\n",b"next\r\n"])
                await resume.close()
                print(f"Compact Robot36 transfer: {payload} payload bytes including footer; raster {len(raster)} bytes")
        finally:
            gateway.close()
            await gateway.wait_closed()

    async def test_compact_pacing_preserves_serial_rate(self):
        data = b"x"*960
        with patch("web_demo.asyncio.sleep") as sleep:
            chunks = [c async for c in paced_chunks(data, 9600, compact=True)]
            self.assertEqual(b"".join(chunks), data)
            self.assertEqual(len(chunks), 3)
            self.assertAlmostEqual(sum(c.args[0] for c in sleep.call_args_list), 1.0)
        self.assertEqual([c async for c in paced_chunks(data, 0, compact=True)], [data])

    async def test_bounded_replay(self):
        link=CompactLink()
        with patch("compact_link.WINDOW",32):
            await link.send_json({"type":"output","text":"1234"})
            with self.assertRaises(ConnectionError):
                await link.send_bytes(b"x"*50)
        await link.close()
        self.assertTrue(link.closed)
        self.assertEqual(link.buffered,0)

    async def test_shell_assets_are_public_and_worker_never_caches_donations(self):
        async with TestClient(TestServer(Demo(["http://test.local"]).app())) as client:
            for path in ("/","/sw.js","/manifest.webmanifest","/nic.svg","/nic-192.png","/nic-512.png","/app.js?v=1.2.24"):
                r=await client.get(path); self.assertEqual(r.status,200); await r.read()
            r=await client.get("/sw.js");self.assertEqual(r.headers["Cache-Control"],"no-cache")
            worker=await r.text()
            self.assertIn('if(!urls.has(url))return',worker)
            self.assertNotIn('donations/status',worker)
            r=await client.get("/app.js?v=1.2.24")
            self.assertIn("max-age",r.headers["Cache-Control"])
            await r.read()
            r=await client.get("/donations/status")
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            await r.read()

if __name__=="__main__":unittest.main()
