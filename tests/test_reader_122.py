import asyncio,json,sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch,AsyncMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"telnet-server"))
from retrieval import Source,parse_feed,deduplicate
from knowledge import read_feed,doi_lookup,route_query,open_source

class Feeds(unittest.IsolatedAsyncioTestCase):
    def test_description_and_links(self):
        raw='<rss><channel><item><title>A report</title><link>https://publisher.example/story</link><description><![CDATA[<p>First paragraph with <a href="/detail">details</a>.</p><p>Second paragraph. '+('Text '*70)+'</p>]]></description></item></channel></rss>'
        x=parse_feed(raw,base="https://publisher.example/rss")[0]
        self.assertIn("First paragraph with details.",x.feed_body.replace("details .","details."))
        self.assertIn("\n\nSecond paragraph",x.feed_body)
        self.assertIn(("details","https://publisher.example/detail"),x.links)
    def test_json_feed(self):
        x=parse_feed(json.dumps({"version":"https://jsonfeed.org/version/1.1","title":"Research","items":[{"url":"https://example.org/report","title":"Paper","content_html":"<p>First.</p><p>Second.</p>"}]}))[0]
        self.assertEqual(x.feed_body,"First.\n\nSecond.")
    def test_iso_stale_news(self):
        s=Source("Physics discovery","https://example.org/p","Physics discovery",published=(datetime.now(timezone.utc)-timedelta(days=90)).isoformat())
        self.assertEqual(deduplicate([s],"physics news",news=True),[])
    async def test_feed_discovery(self):
        async def fetch(session,url,params=None):
            if url=="https://example.org/":return '<link rel="alternate" type="application/rss+xml" href="/rss">',url
            if url=="https://example.org/rss":return '<rss><channel><item><title>Report</title><link>https://example.org/report</link></item></channel></rss>',url
            raise AssertionError(url)
        with patch("knowledge.fetch",fetch):
            result=await read_feed("https://example.org/")
        self.assertEqual(result[0].url,"https://example.org/report")
    async def test_direct_feed_recovers_publisher_story(self):
        origin=Source("A dedicated computer research report","https://example.org/old","Excerpt",kind="feed",snippet_only=True,publisher_url="https://example.org/")
        target="https://example.org/new"
        async def fetch(session,url,params=None):
            if url==origin.url:raise ValueError("unavailable")
            if url==origin.publisher_url:return '<a href="/new">A dedicated computer research report</a>',url
            if url==target:return "<title>A dedicated computer research report</title><article><p>"+("Full publisher text on computer research. "*20)+"</p></article>",url
            raise ValueError("not found")
        with patch("knowledge.fetch",fetch):
            result=await open_source(origin)
        self.assertEqual(result.url,target)
        self.assertIn("Full publisher text",result.text)
        self.assertNotIn("Related coverage (not the original",result.text)

class OA(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_sources_and_confirmed_links(self):
        active=set()
        async def fetch(session,url,params=None):
            active.add(url);await asyncio.sleep(.01)
            if "openalex" in url:
                return json.dumps({"title":"Research","best_oa_location":{"is_oa":True,"pdf_url":"https://repo.example/open.pdf"},"locations":[{"is_oa":False,"pdf_url":"https://repo.example/closed.pdf"}]}),url
            if "semanticscholar" in url:
                return json.dumps({"isOpenAccess":True,"openAccessPdf":{"url":"https://preprint.example/new.pdf"}}),url
            if "crossref" in url:
                return json.dumps({"message":{"title":["Research"],"link":[{"content-type":"application/pdf","URL":"https://publisher.example/paid.pdf"}]}}),url
            raise ValueError("unexpected")
        with patch("knowledge.fetch",fetch),patch("knowledge.epmc_search",new=AsyncMock(return_value=[])),patch("knowledge.paced",new=AsyncMock()):
            out=await doi_lookup("https://doi.org/10.1234/abc")
        self.assertEqual(len(active),3)
        self.assertEqual(out[0].links[0][1],":pdf https://repo.example/open.pdf")
        self.assertIn(("Open PDF / Semantic Scholar",":pdf https://preprint.example/new.pdf"),out[0].links)
        self.assertFalse(any("closed.pdf" in u for _,u in out[0].links))
        self.assertIn(("Try publisher PDF (access may be restricted)",":pdf https://publisher.example/paid.pdf"),out[0].links)
    def test_doi_routes(self):
        self.assertEqual(route_query(":oa 10.1234/abc"),("doi","10.1234/abc"))
        self.assertEqual(route_query(":oa paper title"),("oa","paper title"))
        self.assertEqual(route_query("doi:10.1234/abc"),("doi","10.1234/abc"))

class BoardAreas(unittest.IsolatedAsyncioTestCase):
    async def test_cash_exchange_and_plain_spam_policy(self):
        import board
        self.assertEqual(await board.moderate({},"BTC for cash","Offering: BTC | Seeking in exchange: Euro | Proposed public meeting area or venue: Main station LIDL landing ramp | Details: no weapons",exchange=True),"accept")
        self.assertEqual(await board.moderate({},"Short offer","rice for batteries",exchange=True),"accept")
        self.assertEqual(await board.moderate({},"Buy cheap Viagra","Discount penis enlargement pills today"),"tone")
    def test_area_aggregation_and_country_fallback(self):
        import board,os,tempfile
        self.assertEqual(board.board_key("DE:duisburg"),"local:DE:rhine-ruhr")
        self.assertEqual(board.board_key("DE:Düsseldorf"),"local:DE:rhine-ruhr")
        self.assertEqual(board.region_for_record({"country":{"iso_code":"DE"},"city":{"names":{"en":"Duisburg"}}}),("DE","rhine-ruhr"))
        self.assertEqual(board.region_for_record({"country":{"iso_code":"US"},"city":{"names":{"en":"Smalltown"}},"subdivisions":[{"names":{"en":"Oregon"}}]}),("US","oregon"))
        self.assertEqual(board.region_for_record({"country":{"iso_code":"US"},"city":{"names":{"en":"Smalltown"}}}),("US",""))
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"BOARD_DB":d+"/board.db"}):
            board.post("exchange:local:DE:duisburg","Original","old local ad")
            board.post("exchange:local:DE:essen","Neighbour","nearby local ad")
            board.post("exchange:local:DE:rhine-ruhr","New","area ad")
            board.post("exchange:local:DE:berlin","Distant","not local")
            self.assertEqual(len(board.list_posts("exchange:"+board.board_key("DE:duisburg"))),3)

class Graphs(unittest.TestCase):
    def test_intraday_hq_and_ascii_axes(self):
        from stations import comparison_lines,period_points,market_picture,chart_lines,comparison_series
        from PIL import Image
        from io import BytesIO
        t=int(datetime(2026,12,14,tzinfo=timezone.utc).timestamp())
        points=[(t+i*3600,100+i/12+(i%6)/10) for i in range(7*24)]
        a=({"symbol":"BTC-EUR","currency":"EUR","instrumentType":"CRYPTOCURRENCY","nic_interval":"1h"},points)
        b=({"symbol":"NVDA","currency":"USD","instrumentType":"EQUITY","nic_interval":"1h"},[(ts,90+(i%13)*.5+i/20) for i,(ts,v) in enumerate(points)])
        self.assertEqual(len(period_points(*a,"week")),7)
        self.assertEqual(len(period_points(*a,"week",intraday=True)),168)
        self.assertGreater(len(comparison_series(a,b,"week",intraday=True)[0]),7)
        plot="\n".join(comparison_lines(a,b,"week",78,24))
        self.assertIn("A BTC-EUR",plot);self.assertIn("B NVDA",plot);self.assertIn("A:168 B:168 pts",plot)
        self.assertIn("14.12",plot);self.assertIn("20.12",plot)
        text=chart_lines(*a,"week",78,24)
        self.assertTrue(any(x.count("+")>=3 for x in text))
        self.assertIn("(168 pts)"," ".join(text))
        self.assertIn("* Observed 1h bars"," ".join(text))
        for mode,size,dim in (("jpeg","full",(320,240)),("robot36","frame",(320,240)),("robot24","tiny",(160,120)),("robot72","huge",(320,240))):
            im=Image.open(BytesIO(market_picture([a,b],"week",size,mode)))
            self.assertEqual(im.size,dim)

    def test_ascii_only_marks_actual_samples(self):
        from stations import chart_lines, grid_observations, comparison_lines
        t=int(datetime(2026,12,14,tzinfo=timezone.utc).timestamp())
        meta={"symbol":"BTC-USD","instrumentType":"CRYPTOCURRENCY","nic_interval":"1h"}
        points=[(t,10),(t+2*3600,12),(t+6*86400,11)]
        width=78;rows=9
        lines=chart_lines(meta,points,"week",width,24)
        # Three genuine samples, no fabricated points in the long outage.
        trace=[row[6:] for row in lines[4:4+rows]]
        self.assertEqual(sum(row.count("*") for row in trace),3)
        self.assertTrue(all(set(row)<=set(" *") for row in trace))
        self.assertIn("(3 pts)",lines[3])
        # Every plotted glyph is backed by at least one sample, including overlap.
        grid=[list("     ") for _ in range(3)]
        grid_observations(grid,[(0,0),(4,2),(4,2)],"A")
        grid_observations(grid,[(4,2),(1,1)],"B")
        grid_observations(grid,[(4,2)],"A")
        self.assertEqual(["".join(row) for row in grid],["A    "," B   ","    *"])

    def test_comparison_retains_crypto_weekend_and_does_not_bridge_market_closure(self):
        from stations import comparison_series, observation_segments, market_picture, quote_holds, comparison_lines
        from io import BytesIO
        from PIL import Image
        t=int(datetime(2026,12,14,tzinfo=timezone.utc).timestamp())
        points=[(t+i*3600,100+i/12+(i%6)/10) for i in range(7*24)]
        shares=[(ts,90+(i%13)*.5+i/20) for i,(ts,v) in enumerate(points) if i//24<5 and 14<=i%24<=20]
        a=({"symbol":"BTC-EUR","currency":"EUR","instrumentType":"CRYPTOCURRENCY","nic_interval":"1h"},points)
        b=({"symbol":"NVDA","currency":"USD","instrumentType":"EQUITY","nic_interval":"1h"},shares)
        aa,bb=comparison_series(a,b,"week",intraday=True)
        self.assertEqual([x[0] for x in bb],[x[0] for x in shares])
        self.assertEqual(aa[-1][0],points[-1][0])
        self.assertEqual(len(observation_segments(bb,"week",b[0],True)),5)
        self.assertEqual(len(observation_segments(aa,"week",a[0],True)),1)
        holds=quote_holds(observation_segments(bb,"week",b[0],True),b[0],aa[-1][0])
        self.assertEqual(len(holds),5)
        self.assertEqual(holds[-1],(bb[-1][0],aa[-1][0],bb[-1][1]))
        self.assertEqual(quote_holds(observation_segments(aa,"week",a[0],True),a[0],aa[-1][0]),[])
        text=comparison_lines(a,b,"week",78,24)
        self.assertIn("A/B observed bars", " ".join(text))
        for row in text[3:12]:
            self.assertTrue(set(row[9:])<=set(" AB*"))
        im=Image.open(BytesIO(market_picture([a,b],"week","frame","robot36"))).convert("RGB")
        pixels=list(im.getdata())
        self.assertGreater(sum(g>r+30 and b>r+30 for r,g,b in pixels),100)
        self.assertGreater(sum(r>g+30 and r>b+50 for r,g,b in pixels),100)

    def test_six_month_daily_closes_connect_normal_weekends(self):
        from stations import observation_segments, market_picture
        from io import BytesIO
        from PIL import Image
        t=int(datetime(2026,6,22,tzinfo=timezone.utc).timestamp())
        meta={"symbol":"NVDA","currency":"USD","instrumentType":"EQUITY","nic_interval":"1d"}
        shares=[(t+i*86400,100+i/6+(i%11)) for i in range(180) if i%7<5]
        self.assertEqual(len(observation_segments(shares,"halfyear",meta,True)),1)
        # Missing an entire week must not produce an invented trend.
        missing=[x for x in shares if not t+60*86400<=x[0]<=t+70*86400]
        self.assertEqual(len(observation_segments(missing,"halfyear",meta,True)),2)
        im=Image.open(BytesIO(market_picture([(meta,shares)],"halfyear","full","robot36")))
        self.assertEqual(im.size,(320,240))

class Comics(unittest.IsolatedAsyncioTestCase):
    async def test_xkcd_by_number_and_smbc_images(self):
        from stations import comic_search,_comic_cache
        _comic_cache.clear()
        fake={"num":123,"safe_title":"Archive","img":"https://imgs.xkcd.com/comics/archive.png","alt":"Caption","transcript":"Text transcript"}
        with patch("stations.fetch",new=AsyncMock(return_value=(json.dumps(fake),"https://xkcd.com/123/info.0.json"))) as f:
            result=await comic_search("123")
            self.assertIn("123/info.0.json",f.call_args.args[1])
            self.assertIn("Text transcript",result[0].text)
        xml='<rss><channel><item><title>SMBC example</title><link>https://www.smbc-comics.com/comic/example</link><description><![CDATA[<img src="https://www.smbc-comics.com/comics/example.webp">]]></description></item></channel></rss>'
        with patch("knowledge.fetch",new=AsyncMock(return_value=(xml,"https://www.smbc-comics.com/comic/rss"))):
            result=await comic_search("smbc")
        self.assertEqual(result[0].images[0][1],"https://www.smbc-comics.com/comics/example.webp")

class PublicationDates(unittest.TestCase):
    def test_metadata_and_footer_date(self):
        from retrieval import extract_published,dated_contents
        self.assertEqual(extract_published('<meta property="article:published_time" content="2026-12-19T10:00:00Z">'),"2026-12-19T10:00:00Z")
        self.assertEqual(extract_published('<meta property="article:modified_time" content="2026-12-20">'),"")
        self.assertEqual(extract_published('<article><time datetime="2026-12-20">Updated</time></article>'),"")
        self.assertEqual(extract_published('<script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","datePublished":"2026-12-19"}]}</script>'),"2026-12-19")
        self.assertEqual(dated_contents(Source("Example","https://example.org","A paragraph.\nPublished: 2026-12-19")),("2026-12-19",["A paragraph."]))
