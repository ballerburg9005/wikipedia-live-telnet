"""Browser bridge tests: real Telnet negotiation and WebSocket picture filtering."""
import asyncio
import hashlib
import json
import sys
import unittest
from pathlib import Path

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
import telnetlib3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from web_demo import Demo, Setup
from picture_receiver import BEGIN
import base64


class BrowserDemoTests(unittest.IsolatedAsyncioTestCase):
    def test_setup_only_responds_to_complete_expected_prompt(self):
        s = Setup(52, 24)
        self.assertIsNone(s.feed(b"Terminal si"))
        self.assertEqual(s.feed(b"ze [80x24]: "), b"52x24\r\n")
        self.assertEqual(s.feed(b"Terminal type [ansi]: "), b"ansi\r\n")
        self.assertEqual(s.feed(b"Character set [ASCII]: "), b"ASCII\r\n")
        self.assertIsNone(s.feed(b"Access check: 2 + 3 = "))
        self.assertEqual(s.feed(b"Wiki> "), b":pictures companion\r\n")
        self.assertTrue(s.done)
        self.assertIsNone(s.feed(b"Wiki> "))

    async def test_real_telnet_to_websocket_and_binary_picture(self):
        jpeg = b"\xff\xd8fake\xff\xd9"
        frame = BEGIN + str(len(jpeg)).encode() + b" " + hashlib.sha256(jpeg).hexdigest().encode() + b"\r\n" + base64.b64encode(jpeg) + b"\r\nEND RNET-JPEG"
        received = []

        async def line(reader):
            value = b""
            while True:
                c = await reader.read(1)
                if not c:
                    return value
                value += c
                if c == b"\n":
                    return value

        async def shell(reader, writer):
            try:
                for prompt in (b"Terminal size [80x24]: ", b"Terminal type [ansi]: ",
                               b"Character set [ASCII]: ", b"Access check: 2 + 3 = ",
                               b"Wiki> ", b"Wiki> "):
                    writer.write(prompt)
                    received.append(await line(reader))
                writer.write(b"Before\r\n" + frame[:19])
                await writer.drain()
                await asyncio.sleep(.01)
                writer.write(frame[19:] + b"\r\nAfter\r\n")
                await writer.drain()
                await asyncio.sleep(.2)
            finally:
                writer.close()

        gateway = await telnetlib3.create_server(host="127.0.0.1", port=0, shell=shell,
                                                encoding=False, connect_maxwait=0.3)
        port = gateway.sockets[0].getsockname()[1]
        demo = Demo(["http://test.local"], port)
        try:
            async with TestClient(TestServer(demo.app())) as client:
                page = await client.get("/")
                self.assertEqual(page.status, 200)
                html=await page.text()
                self.assertIn("GRAPHICS TERMINAL / 02",html)
                self.assertIn('value="robot36" selected',html)
                self.assertNotIn("Play Robot36 audio",html)
                self.assertIn("9600 baud",html)
                denied = await client.get("/ws", headers={"Origin": "https://foreign.invalid"})
                self.assertEqual(denied.status, 403)
                async with client.ws_connect("/ws?size=52x24", headers={"Origin":"http://test.local"}) as ws:
                    shown = ""
                    picture = None
                    answered = tried = False
                    for _ in range(25):
                        msg = await asyncio.wait_for(ws.receive(), 8)
                        if msg.type == WSMsgType.BINARY:
                            picture = msg.data
                        elif msg.type == WSMsgType.TEXT:
                            data = json.loads(msg.data)
                            if data["type"] == "output":
                                shown += data["text"]
                                if "Access check:" in shown and not answered:
                                    await ws.send_str("5\r\n")
                                    answered = True
                                if shown.count("Wiki> ") >= 2 and not tried:
                                    await ws.send_str("Osborne 1\r\n")
                                    tried = True
                        else:
                            break
                        if picture and "After" in shown:
                            break
                    self.assertEqual(picture, jpeg)
                    self.assertIn("Before", shown)
                    self.assertNotIn("Picture received on companion display", shown)
                    self.assertIn("After", shown)
                    self.assertNotIn("BEGIN RNET-JPEG", shown)
                    self.assertEqual(received, [b"52x24\r\n", b"ansi\r\n", b"ASCII\r\n",
                                                b"5\r\n", b":pictures companion\r\n", b"Osborne 1\r\n"])
                await asyncio.sleep(.1)
                self.assertEqual(demo.active, 0)
        finally:
            gateway.close()
            await gateway.wait_closed()

    async def test_websocket_heartbeats_do_not_extend_input_idle(self):
        from unittest.mock import AsyncMock, Mock, patch
        reader = asyncio.StreamReader()
        writer = Mock()
        writer.drain = AsyncMock()
        demo = Demo(["http://test.local"])
        with patch("web_demo.IDLE_TIME", 0.18), patch(
            "web_demo.telnetlib3.open_connection",
            new=AsyncMock(return_value=(reader, writer))
        ):
            async with TestClient(TestServer(demo.app())) as client:
                async with client.ws_connect("/ws", headers={"Origin":"http://test.local"}) as ws:
                    await ws.receive()  # Dialing
                    await ws.receive()  # Connected
                    for _ in range(3):
                        await ws.ping(b"test")
                        await asyncio.sleep(0.04)
                    msg = await asyncio.wait_for(ws.receive(), 0.6)
                    self.assertIn(msg.type, (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.CLOSING))
                await asyncio.sleep(0.04)
                self.assertEqual(demo.active, 0)

    async def test_robot36_switches_to_voice_and_drops_data_until_carrier_returns(self):
        from io import BytesIO
        from PIL import Image
        from unittest.mock import patch
        from sstv_tx import SAMPLES, RATE
        buf=BytesIO()
        Image.new("RGB",(32,24),(200,40,50)).save(buf,format="GIF")
        raster=buf.getvalue()
        frame=(b"BEGIN RNET-R36 "+str(len(raster)).encode()+b" "+
               hashlib.sha256(raster).hexdigest().encode()+b"\r\n"+
               base64.b64encode(raster)+b"\r\nEND RNET-R36")
        got=asyncio.Future()
        release=asyncio.Event()

        async def line(reader):
            value=b""
            while (c:=await reader.read(1)):
                value+=c
                if c==b"\n":break
            return value

        async def shell(reader,writer):
            try:
                for prompt in (b"Terminal size [80x24]: ",b"Terminal type [ansi]: ",
                               b"Character set [ASCII]: ",b"Access check: 2 + 3 = ",b"Wiki> "):
                    writer.write(prompt);await writer.drain();await line(reader)
                writer.write(b"Article body\r\n"+frame+b"\r\nPage 2/13 h/l Enter:links\r\n");await writer.drain()
                got.set_result(await asyncio.wait_for(reader.read(1),8))
            finally:
                writer.close()

        async def accelerated_stream(ws,pcm):
            # Real encoder and framing, shortened playback for the regression.
            await ws.send_bytes(pcm[:9600])
            await release.wait()
            for at in range(9600,len(pcm),9600):await ws.send_bytes(pcm[at:at+9600])

        gateway=await telnetlib3.create_server(host="127.0.0.1",port=0,shell=shell,
                                               encoding=False,connect_maxwait=.3)
        port=gateway.sockets[0].getsockname()[1]
        try:
            with patch("web_demo.stream_pcm",new=accelerated_stream):
                async with TestClient(TestServer(Demo(["http://test.local"],port).app())) as client:
                    async with client.ws_connect("/ws?picture=robot36",headers={"Origin":"http://test.local"}) as ws:
                        shown="";answered=False;pcm=bytearray();finished=False
                        while not finished:
                            msg=await asyncio.wait_for(ws.receive(),8)
                            if msg.type==WSMsgType.BINARY:
                                self.assertFalse(msg.data.startswith(b"GIF"))
                                pcm.extend(msg.data)
                                if len(pcm)==9600:
                                    await ws.send_str("j")
                                    await asyncio.sleep(.15)
                                    self.assertFalse(got.done(),"Data passed to gateway during SSTV")
                                    release.set()
                            elif msg.type==WSMsgType.TEXT:
                                d=json.loads(msg.data)
                                if d["type"]=="output":
                                    shown+=d["text"]
                                    if "Access check:" in shown and not answered:
                                        await ws.send_str("5\r\n");answered=True
                                elif d["type"]=="sstv_start":
                                    self.assertEqual((d["rate"],d["samples"],d["format"]),(RATE,SAMPLES,"s16le"))
                                    self.assertIn("Article body",shown)
                                    self.assertNotIn("Page 2/13",shown)
                                elif d["type"]=="sstv_end":
                                    self.assertTrue(d["ok"]);self.assertNotIn("Page 2/13",shown);finished=True
                                elif d["type"]=="picture":
                                    self.fail("A Robot36 raster was sent to the browser")
                            else:self.fail("Connection closed during SSTV")
                        self.assertEqual(len(pcm),2*SAMPLES)
                        while "Page 2/13" not in shown:
                            msg=await asyncio.wait_for(ws.receive(),3)
                            self.assertEqual(msg.type,WSMsgType.TEXT)
                            d=json.loads(msg.data)
                            if d["type"]=="output":shown+=d["text"]
                        await ws.send_str("k")
                        self.assertEqual(await asyncio.wait_for(got,3),b"k")
        finally:
            release.set()
            gateway.close();await gateway.wait_closed()

    async def test_voice_clock_sends_samples_at_real_signal_rate(self):
        from web_demo import stream_pcm
        clock=asyncio.get_running_loop().time
        packets=[]
        class Sink:
            async def send_bytes(self,data):packets.append((clock(),data))
        start=clock()
        await stream_pcm(Sink(),b"\x00\x00"*80,rate=1000,chunk_samples=20)
        self.assertEqual([len(data) for _,data in packets],[40]*4)
        self.assertGreaterEqual(packets[-1][0]-packets[0][0],.055)
        self.assertGreaterEqual(clock()-start,.075)
