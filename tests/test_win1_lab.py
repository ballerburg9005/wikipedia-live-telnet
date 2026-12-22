"""A Windows 1.x guest uses a transparent serial phone call, not browser setup."""
import asyncio
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient,TestServer
from aiohttp import WSMsgType
import telnetlib3
from web_demo import Demo

class Win1Lab(unittest.IsolatedAsyncioTestCase):
    async def test_vanilla_manual_settings_and_controls(self):
        seen=[]
        answers=[b"40x12\r\n",b"dumb-line\r\n",b"ASCII\r\n",b"none\r\n",b"105\r\n"]
        prompts=[b"Terminal size [80x24]: ",b"Terminal type [dumb]: ",b"Character set [ASCII]: ",b"Graphics channel [none]: ",b"Access check: 100 + 5 = "]
        async def shell(reader,writer):
            try:
                for prompt in prompts:
                    writer.write(prompt);await writer.drain()
                    seen.append(await reader.readline())
                writer.write(b"Wiki> ");await writer.drain()
                seen.append(await reader.read(3))
                writer.write(b"\x1b[2J\x1b[HPage 1/1 q/w r\r\n");await writer.drain()
                await asyncio.sleep(.2)
            finally:writer.close()
        gateway=await telnetlib3.create_server(host="127.0.0.1",port=0,shell=shell,encoding=False,connect_maxwait=.3)
        port=gateway.sockets[0].getsockname()[1]
        try:
            async with TestClient(TestServer(Demo(["http://test.local"],port).app())) as client:
                with patch.object(Demo,"require_lab_assets"):
                    resp=await client.get("/win1")
                self.assertEqual(resp.status,200)
                page=await resp.text()
                self.assertIn("PCDOS200-WIN101-CGA.json",page)
                self.assertIn("https://harddisks.pcjs.org",resp.headers["Content-Security-Policy"])
                self.assertIn("TERMINAL.EXE",page)
                self.assertEqual((await client.get("/win1-assets/secret")).status,404)
                headers={"Origin":"http://test.local"}
                self.assertEqual((await client.get("/win1-ws?host=example.org",headers=headers)).status,400)
                self.assertEqual((await client.get("/win1-ws?baud=0",headers=headers)).status,400)
                self.assertEqual((await client.get("/win1-ws?baud=9600",headers={"Origin":"https://bad.example"})).status,403)
                async with client.ws_connect("/win1-ws?baud=9600",headers=headers) as ws:
                    async def until(token):
                        data=b""
                        while token not in data:
                            msg=await asyncio.wait_for(ws.receive(),4)
                            self.assertEqual(msg.type,WSMsgType.BINARY)
                            data+=msg.data
                        return data
                    for prompt,answer in zip(prompts,answers):
                        await until(prompt)
                        await asyncio.sleep(.03)
                        # No automatic replies: prompt remains outstanding.
                        self.assertEqual(len(seen),answers.index(answer))
                        await ws.send_bytes(answer)
                    await until(b"Wiki> ")
                    # Original controls are neither filtered nor interpreted.
                    await ws.send_bytes(b"\x11\x13q")
                    self.assertIn(b"\x1b[2J\x1b[H",await until(b"Page 1/1 q/w r\r\n"))
                    self.assertEqual(seen,answers+[b"\x11\x13q"])
        finally:gateway.close();await gateway.wait_closed()
