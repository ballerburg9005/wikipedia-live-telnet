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
                    self.assertIn("Picture received on companion display", shown)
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
