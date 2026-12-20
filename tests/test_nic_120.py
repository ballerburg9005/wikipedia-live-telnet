import os,sys,io,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"telnet-server"))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from retrieval import extract_text,parse_wiby,parse_feed
from stations import market_symbols,comparison_series,comparison_lines,market_picture
from sstv_tx import MODES,encode_rgb,sample_count
from media_station import frame_lines
from picture_receiver import decode_frame_packet
from PIL import Image
import board
class NewFeatures(unittest.TestCase):
    def test_html_cleanup(self):
        title,body=extract_text('<title>Retro</title>&lt;body&gt;&lt;p&gt;An actual paragraph of escaped HTML.&lt;/p&gt;&lt;/body&gt;')
        self.assertIn('actual paragraph',body);self.assertNotIn('<body',body)
        self.assertNotIn('<body',parse_wiby('[{"Title":"Retro","URL":"https://example.com","Snippet":"&lt;body&gt;content&lt;/body&gt;"}]')[0].text)
    def test_lifearchitect_public_post_index(self):
        from knowledge import parse_life_posts
        import json
        entry={"title":{"rendered":"Artificial intelligence update"},"link":"https://lifearchitect.ai/example/","date_gmt":"2026-12-19T13:00:00","excerpt":{"rendered":"<p>New report</p>"}}
        result=parse_life_posts(json.dumps([entry]))
        self.assertEqual(result[0].publisher,"LifeArchitect")
        self.assertEqual(result[0].links[0][1],entry["link"])
        self.assertTrue(result[0].published.endswith("Z"))
    def test_feed_original_link(self):
        source=parse_feed('<rss><channel><item><title>News</title><link>https://example.com/story</link></item></channel></rss>')[0]
        self.assertIn(("Open source URL","https://example.com/story"),source.links)
    def test_market(self):
        self.assertEqual(market_symbols("BTC in EUR"),["BTC-EUR"])
        self.assertEqual(market_symbols("BTC vs gold"),["BTC-USD","GC=F"])
        a=({"symbol":"BTC-USD"},[(1700000000,100),(1700086400,110),(1700172800,120)])
        b=({"symbol":"GC=F"},[(1700000000,10),(1700086400,9),(1700172800,11)])
        pts=comparison_series(a,b,"week"); self.assertAlmostEqual(pts[0][-1][1],20);self.assertAlmostEqual(pts[1][-1][1],10)
        self.assertIn("BTC-USD vs GC=F",comparison_lines(a,b,"week",78,20)[0])
        im=Image.open(io.BytesIO(market_picture([a,b],"week","huge","robot72")));self.assertEqual(im.size,(320,240))
    def test_board_aggregate_and_tone(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"BOARD_DB":d+"/board.db"}):
            self.assertTrue(board.post("local:DE:berlin","Radio test","A helpful report on radio conditions."))
            self.assertTrue(board.post("country:US","Solar data","Observation of the solar conditions."))
            self.assertEqual(len(board.list_posts("region:EU")),1)
            self.assertEqual(len(board.list_posts("country:DE")),1)
            self.assertEqual(len(board.list_posts("global")),2)
            img=io.BytesIO();Image.new("RGB",(10,10),"red").save(img,format="JPEG")
            ident=board.post("exchange:local:DE:berlin","Battery exchange","Offering batteries | seeking rice",jpeg=img.getvalue())
            self.assertEqual(len(board.list_posts("exchange:country:DE")),1)
            self.assertEqual(board.get_image(ident),img.getvalue())
            self.assertEqual(len(board.list_posts("global")),2)
            self.assertFalse(board.precheck("hiiii!!!","hiiii!!! I just want to say hello"))
            self.assertFalse(board.precheck("spam offer","Buy this amazing shit for money now"))
            self.assertTrue(board.precheck("Radio test","A helpful report on radio conditions."))
            self.assertFalse(board.precheck("Contact details","Please contact me at someone@example.com about the offer."))
    def test_modes(self):
        for mode,(w,h,line,*_) in MODES.items():
            pcm=encode_rgb(bytes([20,140,200])*(w*h),mode=mode,noise=0)
            self.assertEqual(len(pcm),sample_count(mode)*2)
            b=io.BytesIO();Image.new("RGB",(w,h),"red").save(b,format="GIF")
            codec=mode.lower()
            frame="\r\n".join(frame_lines(b.getvalue(),64,codec)).encode()
            self.assertEqual(decode_frame_packet(frame),(codec,b.getvalue()))

class Ai120(unittest.IsolatedAsyncioTestCase):
    async def test_week_news_excludes_wikipedia_and_undated(self):
        from retrieval import Source,retrieve_evidence
        from datetime import datetime,timezone
        now=datetime.now(timezone.utc).isoformat()
        good=Source("AGI research update","https://example.com/agi","AI evaluation report",published=now)
        wrong=Source("Agi Jambor","https://example.org/piano","Pianist",published=now)
        undated=Source("AGI research","https://example.com/old","artificial intelligence")
        with patch("retrieval.retrieve",new=AsyncMock(return_value=[good,wrong,undated])) as web,patch("retrieval.wiki_evidence",new=AsyncMock()) as wiki:
            self.assertEqual(await retrieve_evidence("what is new this week AGI?"),[good])
            wiki.assert_not_awaited();self.assertIn("news",web.call_args.args[0])
    async def test_provider_specific_quota_falls_back(self):
        import research
        from retrieval import Source
        cfg=research.load_config("/nonexistent");cfg["API_KEY"]="fake";research.MODEL_CALLS.clear()
        service=research.ResearchService(cfg);events=[]
        async def emit(k,t=""):events.append((k,t))
        async def stream(c,m,**kw):
            if c["MODEL_NAME"]==cfg["ANSWER_MODEL"]:
                raise research.RateLimitedError("60",provider_route=True)
            yield "Grounded answer [1]"
        with patch("research.retrieve_evidence",new=AsyncMock(return_value=[Source("Ref","https://example.org","Evidence")])),patch("research.stream_model",side_effect=stream):
            await service.answer({"new_question":"What is a modem?"},emit)
        self.assertIn(("delta","Grounded answer [1]"),events)
        self.assertEqual(len(research.MODEL_CALLS),2)
