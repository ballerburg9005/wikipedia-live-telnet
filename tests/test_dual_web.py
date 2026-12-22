"""The PC laboratory accepts only native serial frames."""
import asyncio,io,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from aiohttp.test_utils import TestClient,TestServer
from aiohttp import WSMsgType
from PIL import Image
import telnetlib3
from web_demo import Demo
from split_link import frame_wire
from cga_codec import cga_payload

class DualWeb(unittest.IsolatedAsyncioTestCase):
    async def test_missing_lab_files_are_not_silent_blank_screens(self):
        async with TestClient(TestServer(Demo(["http://test.local"],23).app())) as client:
            with TemporaryDirectory() as empty, patch("web_demo.ASSETS",Path(empty)):
                for path in ("/dual","/win1"):
                    response=await client.get(path)
                    self.assertEqual(response.status,503)
                    self.assertIn("emulator assets are not installed",await response.text())
                response=await client.get("/dual?utm_source=chatgpt.com",allow_redirects=False)
                self.assertEqual(response.status,302)
                self.assertEqual(response.headers["Location"],"/dual")
    async def test_native_cga(self):
        codec="cga"
        image=Image.new("RGB",(320,240),"cyan")
        stream=io.BytesIO();image.save(stream,format="PNG")
        payload=cga_payload(stream.getvalue(),"full")
        packet=frame_wire(codec,payload)
        received=[]
        async def shell(reader,writer):
            try:
                for prompt in (b"Terminal size [80x24]: ",b"Terminal type [ansi]: ",b"Character set [ASCII]: ",b"Graphics channel [none]: ",b"Access check: 105 + 6 = "):
                    writer.write(prompt);await writer.drain()
                    received.append(await reader.readline())
                writer.write(b"Wiki> ");await writer.drain()
                await asyncio.sleep(.2)
                writer.write(b"Before\r\n"+packet+b"\r\nAfter\r\n");await writer.drain()
                await asyncio.sleep(.5)
            finally:writer.close()
        gateway=await telnetlib3.create_server(host="127.0.0.1",port=0,shell=shell,encoding=False,connect_maxwait=.3)
        port=gateway.sockets[0].getsockname()[1]
        demo=Demo(["http://test.local"],port)
        try:
            async with TestClient(TestServer(demo.app())) as client:
                for invalid in ("bad","webp"):
                    bad=await client.get("/dual-ws?picture="+invalid,headers={"Origin":"http://test.local"})
                    self.assertEqual(bad.status,400)
                bad=await client.get("/dual-ws?baud=0",headers={"Origin":"http://test.local"})
                self.assertEqual(bad.status,400)
                async with client.ws_connect("/dual-ws?baud=9600&picture="+codec,headers={"Origin":"http://test.local"}) as ws:
                    text=b"";answered=False
                    while True:
                        msg=await asyncio.wait_for(ws.receive(),5)
                        if msg.type in (WSMsgType.CLOSE,WSMsgType.CLOSED):break
                        self.assertEqual(msg.type,WSMsgType.BINARY)
                        text+=msg.data
                        if not answered and b"105 + 6 = " in text:
                            await ws.send_bytes(b"111\r\n");answered=True
                        if b"After\r\n" in text:break
                    self.assertIn(b"Before\r\n",text);self.assertIn(b"After\r\n",text)
                    self.assertIn(b"companion cga",received[3])
                    self.assertIn(packet,text)
        finally:gateway.close();await gateway.wait_closed()
