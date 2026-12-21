import io
import unittest
from unittest.mock import AsyncMock, patch
from PIL import Image
from media_station import run_worker, frame_lines
from picture_receiver import decode_frame_packet
from rnet_proxy import FrameFilter
from retrieval import Source,deduplicate,parse_lite,parse_wiby
from source_index import parse_hn
from terminal import Terminal
from test_gateway import Wire,keyboard
import server
from web_demo import Setup
from stations import library_search

class NicTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_wire_encodings(self):
        image=io.BytesIO();Image.effect_noise((400,300),80).convert("RGB").save(image,format="PNG")
        for codec in ("jpeg","webp","gif","pcx","robot36"):
            for kind in ("image","image-tiny","image-huge"):
                data=await run_worker(image.getvalue(),kind+("-"+codec if codec!="jpeg" else ""))
                self.assertLessEqual(len(data),3000 if kind.endswith("tiny") else (48000 if kind.endswith("huge") else 12000))
                with Image.open(io.BytesIO(data)) as decoded:
                    self.assertLessEqual(decoded.width,80 if kind.endswith("tiny") else (320 if kind.endswith("huge") else 160))
                    self.assertEqual(decoded.format,{"jpeg":"JPEG","webp":"WEBP","gif":"GIF","pcx":"PCX","robot36":"GIF"}[codec])
                frame="\r\n".join(frame_lines(data,30,codec)).encode()
                self.assertEqual(decode_frame_packet(frame),(codec,data))
                filt=FrameFilter(typed=True);received=[];visible=b""
                for i in range(0,len(frame),7):
                    v,r=filt.feed(frame[i:i+7]);visible+=v;received.extend(r)
                self.assertEqual(received,[(codec,data)])
                self.assertIn(b"companion display",visible)
    async def test_shortcut_and_modes(self):
        terminal=Terminal(Wire(),cols=80,rows=24,profile="ansi")
        result=await server.select_option(["one","two"],terminal,keyboard(b"jf"),20,"Images",action_keys=("f","t"))
        self.assertEqual(result,("f",1))
        for mode,expected in [("none",b":pictures off\r\n"),("robot36",b":pictures companion robot36\r\n")]:
            setup=Setup(codec=mode)
            for x in (b"Terminal size [80x24]: ",b"Terminal type [ansi]: ",b"Character set [ASCII]: "): setup.feed(x)
            self.assertEqual(setup.feed(b"Wiki> "),expected)
    def test_preferred_only_when_relevant(self):
        preferred=Source("AI research","https://metr.org/blog/ai","AI evaluations",priority=5)
        irrelevant=Source("Cats","https://earthsky.org/cats","cats",priority=100)
        regular=Source("AI research news","https://example.org/news","AI evaluations")
        self.assertEqual(deduplicate([regular,irrelevant,preferred],"AI research")[0],preferred)
        self.assertNotIn(irrelevant,deduplicate([regular,irrelevant,preferred],"AI research"))
        self.assertEqual(parse_lite('<table><tr><td><a class="result-link" href="https://example.org/one">Example</a></td></tr><tr><td class="result-snippet">Details</td></tr></table>')[0].text,"Details")
        self.assertEqual(parse_wiby('[{"Title":"Calculator &amp; repair","URL":"https://example.org/repair","Snippet":"Repair guide"}]')[0].title,"Calculator & repair")
        self.assertEqual(parse_hn('{"hits":[{"objectID":"123","title":"Osborne","url":"https://example.org/osborne"}]}')[0].links[0][1],"https://news.ycombinator.com/item?id=123")
    async def test_library_direct(self):
        with patch("stations.original_archive",new=AsyncMock(return_value=[])) as original:
            await library_search("cs.stackexchange.com_live","Turing")
            original.assert_awaited_once_with("cs.stackexchange.com_live","Turing")

    async def test_transparent_glyph_and_huge_shortcut(self):
        image=io.BytesIO()
        Image.new("RGBA",(200,400),(0,0,0,0)).save(image,format="PNG")
        data=await run_worker(image.getvalue(),"image-huge-gif")
        with Image.open(io.BytesIO(data)) as decoded:
            self.assertEqual(decoded.convert("RGB").getpixel((0,0)),(255,255,255))
            self.assertEqual(decoded.height,240)
        terminal=Terminal(Wire(),cols=80,rows=24,profile="ansi")
        result=await server.select_option(["one","two"],terminal,keyboard(b"jg"),20,"Images",action_keys=("f","t","g"))
        self.assertEqual(result,("g",1))
    async def test_baud_framing(self):
        from web_demo import paced_chunks
        with patch("web_demo.asyncio.sleep",new=AsyncMock()) as sleep:
            chunks=[chunk async for chunk in paced_chunks(b"x"*960,9600)]
            self.assertEqual(b"".join(chunks),b"x"*960)
            self.assertAlmostEqual(sum(c.args[0] for c in sleep.await_args_list),1)
    async def test_market_web_quote_and_history_ranges(self):
        from datetime import datetime, timedelta, timezone
        from stations import chart_lines, market_hint
        self.assertEqual(market_hint("bitcoin"),"BTC-USD")
        start=datetime(2026,6,20,tzinfo=timezone.utc)
        data=({"symbol":"BTC-USD","instrumentType":"CRYPTOCURRENCY","currency":"USD","regularMarketPrice":12345},[(int((start+timedelta(days=i)).timestamp()),100+i) for i in range(184)])
        for period,label,pts in (("fortnight","LAST 14 CALENDAR DAYS",14),("month","LAST 28 CALENDAR DAYS",28),("halfyear","LAST 6 MONTHS",184)):
            text="\n".join(chart_lines(*data,period,78,20))
            self.assertIn(label,text)
            self.assertIn(str(pts)+" pts",text)
        wire=Wire();term=Terminal(wire,cols=80,rows=24)
        conf={"RESEARCH":type("Research",(),{"search":AsyncMock(return_value=[Source("Bitcoin article","https://example.org/bitcoin","Bitcoin")])})()}
        with patch("server.market_data",new=AsyncMock(return_value=data)):
            await server.browse_web(conf,term,keyboard(b"q"),"bitcoin",78,20)
        self.assertIn(b"BTC-USD 12,345.00 USD / price chart",wire.data)
        self.assertIn(b"Bitcoin article",wire.data)
    def test_pmc_figures_and_version(self):
        from knowledge import paper_pmcid,pmc_figure_links
        from version import NIC_BANNER
        from pathlib import Path
        s=Source("Paper","https://pubmed.ncbi.nlm.nih.gov/1/","PMCID: PMC123",kind="paper")
        self.assertEqual(paper_pmcid(s),"PMC123")
        links=pmc_figure_links('<img src="logo.jpg"><figure><img src="https://cdn.ncbi.nlm.nih.gov/pmc/figure.jpg"><figcaption>Figure 1. Data</figcaption></figure>',"https://pmc.ncbi.nlm.nih.gov/articles/PMC123/")
        self.assertEqual(links,[("Figure 1. Data","https://cdn.ncbi.nlm.nih.gov/pmc/figure.jpg")])
        self.assertIn(NIC_BANNER,(Path(__file__).resolve().parents[1]/"tools/web_demo/index.html").read_text())

    def test_explicit_native_graphics_choice(self):
        for text,expected in [("none",("off","jpeg")),("capture pcx",("capture","pcx")),("robot36",("companion","robot36")),("companion gif",("companion","gif")),("invalid",None)]:
            self.assertEqual(server.picture_choice(text),expected)
        setup=Setup(codec="robot36")
        for prompt in (b"Terminal size [80x24]: ",b"Terminal type [ansi]: ",b"Character set [ASCII]: "):setup.feed(prompt)
        self.assertIsNone(setup.feed(b"Graphics chan"))
        self.assertEqual(setup.feed(b"nel [none]: "),b"companion robot36\r\n")
        self.assertIsNone(setup.feed(b"Access check: 501 + 5 = "))
        self.assertEqual(setup.feed(b"Wiki> "),b"")
        self.assertTrue(setup.done)

    async def test_native_companion_display_formats(self):
        from rnet_proxy import PictureStore
        image=io.BytesIO();Image.new("RGB",(200,150),(240,40,0)).save(image,format="PNG")
        store=PictureStore()
        for codec in ("gif","pcx","robot36"):
            data=await run_worker(image.getvalue(),"image-"+codec)
            store.new(data,False,codec)
            _,display,_,status,mime=store.snapshot_media()
            self.assertEqual(mime,"image/png" if codec=="pcx" else "image/gif")
            with Image.open(io.BytesIO(display)) as decoded:self.assertLessEqual(decoded.width,160)
            self.assertIn(codec.upper(),status)
