import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
from retrieval import Source, retrieve, public_wiki_page, bounded_group, parse_lite
from knowledge import open_source
from console import stray_navigation
from terminal import Terminal, read_key
from test_emulator import ScreenWire, key_data
import test_gateway
import server
import aiohttp

FANDOM="https://good-pizza-great-pizza.fandom.com/wiki/Iris"
HTML='<div class="mw-parser-output"><aside><div class="pi-data"><h3>Order</h3><div>Margherita pizza</div></div></aside><p>Iris visits the pizzeria.</p><h2>Orders</h2><table><tr><th>Order</th><td>Cheese pizza</td></tr></table><p><a href="/wiki/Pizza">Pizza recipe</a></p></div>'
class WebLegacyFeedback(unittest.IsolatedAsyncioTestCase):
    async def test_native_fandom_direct_and_lazy(self):
        async def fake(session,url,params=None):
            self.assertEqual(url,"https://good-pizza-great-pizza.fandom.com/api.php")
            self.assertEqual(params["action"],"parse")
            self.assertEqual(params["page"],"Iris")
            return json.dumps({"parse":{"title":"Iris","text":HTML}}),url
        with patch("retrieval.fetch",fake):
            direct=await retrieve(FANDOM,report_failure=True)
            selected=await open_source(Source("Iris",FANDOM,"Preview",snippet_only=True))
        for page in [direct[0],selected]:
            self.assertIn("Iris visits the pizzeria",page.text)
            self.assertIn("Margherita pizza",page.text)
            self.assertIn("Order | Cheese pizza",page.text)
            self.assertIn(("Pizza recipe","https://good-pizza-great-pizza.fandom.com/wiki/Pizza"),page.links)
            self.assertTrue(page.opened);self.assertFalse(page.snippet_only)
    async def test_public_wiki_site_search(self):
        async def fake(session,url,params=None):
            self.assertEqual(url,"https://good-pizza-great-pizza.fandom.com/api.php")
            self.assertEqual(params["list"],"search")
            self.assertEqual(params["srsearch"],"Iris")
            return json.dumps({"query":{"search":[{"title":"Iris","snippet":"Character"}]}}),url
        with patch("retrieval.fetch",fake):
            records=await retrieve("site:good-pizza-great-pizza.fandom.com Iris")
        self.assertEqual(records[0].url,FANDOM)
        self.assertTrue(records[0].snippet_only)
    async def test_error_not_evidence_private_never_fetched(self):
        fake=AsyncMock(side_effect=aiohttp.ClientConnectionError("private diagnostic detail"))
        with patch("retrieval.fetch",fake):
            report=await retrieve("https://example.com/blocked",report_failure=True)
            self.assertEqual(report[0].kind,"unavailable")
            self.assertIn("connection failed",report[0].text)
            self.assertNotIn("private diagnostic",report[0].text)
            self.assertEqual(await retrieve("https://example.com/blocked"),[])
            fake.reset_mock()
            self.assertEqual(await retrieve("http://127.0.0.1/"),[])
            fake.assert_not_awaited()
    async def test_slow_provider_keeps_completed_results(self):
        async def fast():return ["record"]
        async def slow():await asyncio.sleep(10);return ["late"]
        self.assertEqual(await bounded_group([fast(),slow()],.01),[["record"],[]])
    def test_title_only_lite(self):
        records=parse_lite('<table><tr><td><a class="result-link" href="'+FANDOM+'">Iris | Good Pizza Great Pizza Wiki</a></td></tr></table>')
        self.assertEqual(records[0].text,records[0].title)
    async def test_line_mode_repeat_exit(self):
        keys=key_data(b"qqqqq\r\nwwww\r\nWindows\r\n");keys.line_mode=True
        self.assertEqual(await read_key(keys),"q")
        self.assertEqual(await read_key(keys),"w")
        self.assertEqual(await read_key(keys),"\x1b")
        for value in ("q","w","qqqqq","wqq","W","4j","12L","jjjj","KKK"):
            self.assertTrue(stray_navigation(value))
        for value in ("Windows","Q fever",":find Q","www.example.com","wiki","J","12","4j satellite"):
            self.assertFalse(stray_navigation(value))
    async def test_navigation_visible_on_short_screens(self):
        for profile in ("dumb","osborne","ansi","vt52"):
            for cols,rows in ((20,8),(40,12),(80,16)):
                with self.subTest(profile=profile,cols=cols,rows=rows):
                    wire=ScreenWire(cols,rows,profile)
                    term=Terminal(wire,profile=profile,cols=cols,rows=rows)
                    await server.select_option(["one"]*80,term,key_data(b"jq"),term.body_rows,"Results")
                    first="\n".join(wire.snapshots[0])
                    self.assertIn("Page 1/",first);self.assertIn("q/w:exit",first)
                    self.assertIn("Enter:go",first)
                    wire=ScreenWire(cols,rows,profile)
                    term=Terminal(wire,profile=profile,cols=cols,rows=rows)
                    await server.paginate_article({"AI_ACTIVATED":True,"LANG":"en"},["Body"]*80,term,key_data(b"q"),term.body_rows,term.width,["Body"]*80,[],page_title="Test")
                    first="\n".join(wire.snapshots[0])
                    self.assertIn("Page 1/",first);self.assertIn("q/w",first)

class RealLegacySession(test_gateway.TCPTests):
    async def test_repeated_exit_at_prompt_never_searches_wiki(self):
        reader,writer=await asyncio.open_connection("127.0.0.1",self.port)
        async def until(token):return await asyncio.wait_for(reader.readuntil(token),4)
        async def send(value):writer.write(value);await writer.drain()
        try:
            await until(b"Terminal size");await send(b"80x16\r\n")
            await until(b"Terminal type");await send(b"dumb-line\r\n")
            await until(b"Character set");await send(b"ASCII\r\n")
            await until(b"Graphics channel");await send(b"none\r\n")
            await until(b"Wiki> ")
            await send(b"qqqqq\r\n")
            self.assertIn(b"Already at Wiki>",await until(b"Wiki> "))
            # Prompt guard doesn't block words beginning with navigation keys.
            await send(b":find Windows\r\n")
            await until(b"Enter:go")
            await send(b"wwww\r\n")
            await until(b"Wiki> ")
            await send(b":quit\r\n")
            await until(b"Goodbye!")
        finally:
            writer.close();await writer.wait_closed()
