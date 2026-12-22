"""Counted navigation at the wire: no intermediate redraws or accidental opens."""
import asyncio
import unittest
from unittest.mock import patch, AsyncMock
from aiohttp.test_utils import TestClient, TestServer
from test_gateway import Wire, keyboard
from terminal import Terminal, Keyboard, read_key
from wiki_service import Article
from web_demo import Demo
import server


def fixture(data, profile="dumb", line=False, cols=80, rows=24):
    wire = Wire()
    term = Terminal(wire, profile=profile, cols=cols, rows=rows)
    keys = keyboard(data)
    term.line_mode = keys.line_mode = line
    return wire, term, keys


class CountedNavigation(unittest.IsolatedAsyncioTestCase):
    async def test_line_mode_repeats_are_atomic(self):
        _, _, keys = fixture(b"jjjj\r\n4K\r\0LLL\r2h\r\r12\r\nqqqq\r", line=True)
        self.assertEqual([await read_key(keys, counted=True) for _ in range(8)],
                         ["4j", "4k", "3l", "2h", "\n", "12", "\n", "q"])
        _, _, keys = fixture(b"jjjj", line=False)
        self.assertEqual([await read_key(keys, counted=True) for _ in range(4)], ["j"]*4)

    async def test_raw_dumb_burst_one_repaint(self):
        for profile in ("dumb", "osborne", "ansi-redraw", "vt52-redraw"):
            for data,expected in ((b"jjjj\r",4),(b"\x1b[B\x1bB\x1bOBj\r",4),
                                  (b"jjkj\r",2),(b"ljjk\r",11),(b"jjjjg",("g",4))):
                with self.subTest(profile=profile,data=data):
                    wire,term,keys=fixture(data,profile=profile)
                    result=await server.select_option([f"Item {i}" for i in range(25)],
                        term,keys,10,"Menu",action_keys=("g",))
                    self.assertEqual(result,expected)
                    self.assertEqual(wire.data.count(b"Page "),2)
                    self.assertNotIn(b"1. -> Item 1\r\n",wire.data)

    async def test_burst_waits_for_quiet_and_does_not_accidentally_open(self):
        raw=asyncio.StreamReader();wire=Wire();term=Terminal(wire, profile="dumb");keys=Keyboard(raw)
        task=asyncio.create_task(server.select_option([f"Item {i}" for i in range(20)],term,keys,10,"Menu"))
        try:
            await asyncio.sleep(.01)
            for event in (b"j",b"\x1b[B",b"j",b"\x1bOB"):
                raw.feed_data(event)
                await asyncio.sleep(.04)
                self.assertEqual(wire.data.count(b"Page "),1)
            await asyncio.sleep(.45)
            self.assertEqual(wire.data.count(b"Page "),2)
            self.assertIn(b"4. -> Item 4",wire.data)
            self.assertFalse(task.done())
            raw.feed_data(b"\r\n")
            self.assertEqual(await asyncio.wait_for(task,1),4)
        finally:
            if not task.done():task.cancel()
            raw.feed_eof()

    async def test_article_burst_repaints_only_final_link(self):
        lines=["[Apple] [Berry] [Cherry] [Date] [Elderberry]"]
        article=Article("Start",lines[0],["Apple","Berry","Cherry","Date","Elderberry"])
        wire,term,keys=fixture(b"j\x1b[Bjj\rqq")
        with patch.object(server.WikiService,"page",new=AsyncMock(return_value=Article("Date","Linked article",[]))) as get:
            await server.paginate_article({"LANG":"en","AI_ACTIVATED":False},lines,term,keys,12,78,lines,[],page_title="Start",article=article)
            get.assert_awaited_once_with("Date")
        self.assertIn(b"<Date>",wire.data)
        self.assertNotIn(b"<Apple>",wire.data)
        self.assertNotIn(b"<Berry>",wire.data)
        self.assertNotIn(b"<Cherry>",wire.data)

    async def test_pager_burst_arrow_and_letter(self):
        wire,term,keys=fixture(b"l\x1b[C\x1bBjq")
        state={}
        await server.paginate([f"Line {i}" for i in range(100)],term,keys,10,state=state)
        self.assertEqual(state["page"],4)
        self.assertEqual(wire.data.count(b"Page "),2)
        self.assertIn(b"Page 5/10",wire.data)

    async def test_line_buffered_arrows(self):
        wire,term,keys=fixture(b"\x1b[B"*4+b"\r\r",line=True)
        self.assertEqual(await server.select_option([f"Item {i}" for i in range(10)],term,keys,10,"Menu"),4)
        self.assertEqual(wire.data.count(b"Page "),2)

    async def test_overlong_line_is_not_truncated_into_action(self):
        _, _, keys = fixture(b"j"*129+b"\r1234567\r2j\r", line=True)
        self.assertEqual(await read_key(keys,counted=True),"\x1b")
        self.assertEqual(await read_key(keys,counted=True),"\x1b")
        self.assertEqual(await read_key(keys,counted=True),"2j")

    async def test_menu_one_redraw_and_open(self):
        for data, line in ((b"4j\r", False), (b"jjjj\r\n\r", True),
                           (b"4J\r\n\r\n", True)):
            with self.subTest(data=data):
                wire, term, keys = fixture(data, line=line)
                result = await server.select_option([f"Item {i}" for i in range(12)],
                                                     term, keys, 10, "Menu")
                self.assertEqual(result, 4)
                self.assertEqual(wire.data.count(b"Page 1/2"), 2)
                self.assertIn(b"4. -> Item 4", wire.data)
                self.assertNotIn(b"1. -> Item 1", wire.data)
                self.assertNotIn(b"\x1b", wire.data)

    async def test_menu_cross_page_and_image_action(self):
        for line, data in ((False,b"12j3k7jg"), (True,b"12j\r3k\rjjjjjjj\rG\r")):
            wire, term, keys = fixture(data, line=line)
            result = await server.select_option([f"Page {i}" for i in range(30)],
                                                 term, keys, 10, "PDF",
                                                 action_keys=("f","t","g"))
            self.assertEqual(result, ("g",16))
            self.assertEqual(wire.data.count(b"Page 2/3"), 2)
            self.assertIn(b"16. -> Page 16", wire.data)

    async def test_direct_and_relative_page_selection_still_work(self):
        for line, data in ((False, b"3l2h7\rq"), (True,b"lll\r2h\r7\rQ\r")):
            wire, term, keys = fixture(data, line=line)
            state = {}
            await server.paginate([f"Line {i}" for i in range(100)], term, keys, 10, state=state)
            self.assertEqual(state["page"], 6)
            for page in (1,4,2,7):
                self.assertEqual(wire.data.count(f"Page {page}/10".encode()), 1)
            self.assertNotIn(b"Page 3/10", wire.data)

    async def test_ansi_and_vt52_counted_jump_stays_incremental(self):
        for profile, clear in (("ansi",b"\x1b[2J\x1b[H"), ("vt52",b"\x1bH\x1bJ")):
            wire, term, keys = fixture(b"4j2k\r", profile=profile)
            result = await server.select_option([f"Option {i}" for i in range(12)],
                                                 term, keys, 12, "Menu")
            self.assertEqual(result, 2)
            self.assertEqual(wire.data.count(clear),1)
            self.assertEqual(wire.data.count(b"Option "),12)
            self.assertEqual(wire.data.count(b"Page 1/1"),1)

    async def test_article_link_count_and_wrap(self):
        lines = ["[Apple] [Berry] [Cherry] [Date] [Elderberry]"]
        article = Article("Start", lines[0],["Apple","Berry","Cherry","Date","Elderberry"])
        for line, data in ((False,b"4jr2k\rq"),(True,b"jjjj\rr\rkk\r\rq\r")):
            wire, term, keys = fixture(data,line=line)
            with patch.object(server.WikiService,"page",new=AsyncMock(return_value=Article("Berry","Linked article",[]))) as get:
                await server.paginate_article({"LANG":"en","AI_ACTIVATED":False},lines,term,keys,12,78,lines,[],page_title="Start",article=article)
                get.assert_awaited_once_with("Berry")
            self.assertIn(b"<Date>", wire.data)
            self.assertIn(b"<Berry>", wire.data)
            self.assertNotIn(b"<Apple>", wire.data)

    async def test_toc_absolute_and_relative(self):
        for data,line in ((b"4j\r",False),(b"jjjj\r\r",True),(b"4\r",True)):
            _, term, keys = fixture(data,line=line)
            self.assertEqual(await server.select_option(["one","two","three","four","five"],term,keys,10,"TOC",is_toc=True),3)

    async def test_market_digit_prefix_and_legacy_range(self):
        for data,line in ((b"7jq",False),(b"7j\rq\r",True)):
            wire, term, keys = fixture(data,line=line)
            state={}
            self.assertFalse(await server.paginate(["record"]*100,term,keys,10,
                state=state,extra_keys={"7":"week","v":"week"}))
            self.assertEqual(state["page"],7)
        for data,line in ((b"7\r",False),(b"7\r\n",True),(b"v",False),(b"v\r",True)):
            _,term,keys=fixture(data,line=line)
            self.assertEqual(await server.paginate(["record"],term,keys,10,
                extra_keys={"7":"week","v":"week"}),"week")

    async def test_canonical_emulator_links(self):
        async with TestClient(TestServer(Demo(["http://test.local"]).app())) as client:
            for path in ("/dual","/win1"):
                for suffix in ("?utm_source=chatgpt.com","?state=unsafe&autoStart=false"):
                    response=await client.get(path+suffix,allow_redirects=False)
                    self.assertEqual(response.status,302)
                    self.assertEqual(response.headers["Location"],path)
                    response=await client.get(path+suffix)
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.url.path,path)
                    self.assertEqual(response.url.query_string,"")
