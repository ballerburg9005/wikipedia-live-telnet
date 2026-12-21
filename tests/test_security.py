import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"telnet-server"))
import server
from retrieval import validate_url, public_ip

class URLPolicy(unittest.TestCase):
    def test_denies_nonpublic_and_ambiguous_urls(self):
        for url in ("http://127.0.0.1/","http://[::1]/","http://[::ffff:10.0.0.1]/",
                    "http://[64:ff9b::a00:1]/","http://[2002:a00:1::]/",
                    "http://example.org\\@127.0.0.1/","http://example.org/\n",
                    "http://user:pass@example.org","http://example.org:8080/"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                validate_url(url)
        self.assertEqual(validate_url("https://example.org/"),"https://example.org/")
        self.assertTrue(public_ip("2606:4700:4700::1111"))

class GuestbookLimits(unittest.TestCase):
    def test_limit_no_duplicates(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"GUESTBOOK_DB":str(Path(d)/"guestbook.db")}):
            server.init_guestbook_db()
            self.assertTrue(server.add_guestbook_entry("test","ordinary note"))
            self.assertFalse(server.add_guestbook_entry("test","ordinary note"))
            for i in range(29):self.assertTrue(server.add_guestbook_entry("test",str(i)))
            self.assertFalse(server.add_guestbook_entry("test","extra"))

class Admission(unittest.IsolatedAsyncioTestCase):
    async def test_pre_negotiation_limit_and_release(self):
        cls=server.BoundedTelnetServer
        async def shell(reader,writer):
            await reader.read()
        with patch.object(cls,"MAX_PER_IP",2), patch.object(cls,"MAX_SESSIONS",3):
            listener=await asyncio.get_running_loop().create_server(lambda:cls(shell=shell,encoding=False,limit=32768),host="127.0.0.1",port=0)
            port=listener.sockets[0].getsockname()[1]
            clients=[]
            try:
                for _ in range(3):clients.append(await asyncio.open_connection("127.0.0.1",port))
                refused=await asyncio.wait_for(clients[2][0].read(),2)
                self.assertIn(b"Station busy",refused)
                self.assertEqual(len(cls.active),2)
                clients[0][1].close();await clients[0][1].wait_closed()
                for _ in range(20):
                    if len(cls.active)==1:break
                    await asyncio.sleep(.01)
                self.assertEqual(len(cls.active),1)
                clients.append(await asyncio.open_connection("127.0.0.1",port))
                self.assertEqual(len(cls.active),2)
            finally:
                listener.close()
                for _,writer in clients:writer.close()
                await asyncio.gather(*(w.wait_closed() for _,w in clients),return_exceptions=True)
                for _ in range(20):
                    if not cls.active:break
                    await asyncio.sleep(.01)
                self.assertFalse(cls.active)
                await asyncio.wait_for(listener.wait_closed(),2)

if __name__=="__main__":unittest.main()
