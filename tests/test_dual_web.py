"""Both PC laboratory receive paths preserve serial byte order."""
import asyncio,io,unittest
from aiohttp.test_utils import TestClient,TestServer
from aiohttp import WSMsgType
from PIL import Image
import telnetlib3
from web_demo import Demo
from split_link import frame_wire
from cga_codec import cga_payload
from webp_codec import encode_webp

class DualWeb(unittest.IsolatedAsyncioTestCase):
    async def verify(self,codec):
        image=Image.new("RGB",(320,240),"cyan")
        stream=io.BytesIO();image.save(stream,format="PNG")
        payload=cga_payload(stream.getvalue(),"full") if codec=="cga" else encode_webp(image,20000)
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
                bad=await client.get("/dual-ws?picture=bad",headers={"Origin":"http://test.local"})
                self.assertEqual(bad.status,400)
                async with client.ws_connect("/dual-ws?picture="+codec,headers={"Origin":"http://test.local"}) as ws:
                    text=b"";image_bytes=None;expected=None;events=[];answered=False
                    while True:
                        msg=await asyncio.wait_for(ws.receive(),5)
                        if msg.type in (WSMsgType.CLOSE,WSMsgType.CLOSED):break
                        if msg.type==WSMsgType.TEXT:
                            data=msg.json();events.append(data["type"])
                            if data["type"]=="picture":expected=data["codec"]
                        if msg.type==WSMsgType.BINARY:
                            if expected:image_bytes=msg.data;expected=None
                            else:text+=msg.data
                        if not answered and b"105 + 6 = " in text:
                            await ws.send_bytes(b"111\r\n");answered=True
                        if b"After\r\n" in text:break
                    self.assertIn(b"Before\r\n",text);self.assertIn(b"After\r\n",text)
                    self.assertIn(b"companion "+codec.encode(),received[3])
                    if codec=="webp":
                        self.assertEqual(events,["picture_start","picture"])
                        self.assertEqual(image_bytes,payload);self.assertNotIn(b"BEGIN RNET-",text)
                    else:
                        self.assertEqual(events,[]);self.assertIn(packet,text)
        finally:gateway.close();await gateway.wait_closed()
    async def test_native_cga(self):await self.verify("cga")
    async def test_enhanced_webp(self):await self.verify("webp")
