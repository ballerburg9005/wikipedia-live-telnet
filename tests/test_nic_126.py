import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,AsyncMock,Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"telnet-server"),str(ROOT/"tools")]
import server
import weather_station as weather
from retrieval import Source
from terminal import Terminal
from test_gateway import Wire,keyboard
from stations import observation_lines

class NIC126(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_draft_every_field_without_publish(self):
        for stream in (b"\r\x03q", b"\r\x1bq", b"\r:cancel\rq", b"\r\rq",
                       b"\rTitle\rOffer\r\x03q",
                       b"\rTitle\rOffer\rWanted\rMeeting\r\rN\rN\rq",
                       b"\rTitle\rOffer\rWanted\rMeeting\r\ry\r:cancel\rq"):
            wire=Wire();term=Terminal(wire,cols=52,rows=24,profile="osborne")
            with patch("board.list_posts",return_value=[]),patch("board.post") as post,patch("board.moderate",new=AsyncMock()) as mod:
                await server.show_board({"RESEARCH":SimpleNamespace(config={})},term,keyboard(stream),"global",50,20,exchange=True)
                post.assert_not_called();mod.assert_not_awaited()
            self.assertIn(b"Draft discarded.",wire.data)
    async def test_explicit_confirmation(self):
        wire=Wire();term=Terminal(wire)
        with patch("board.list_posts",return_value=[]),patch("board.post",return_value=True) as post,patch("board.moderate",new=AsyncMock(return_value="accept")):
            await server.show_board({"RESEARCH":SimpleNamespace(config={})},term,keyboard(b"\rHello\rMessage\rn\ry\rq"),"global",78,20)
        post.assert_called_once();self.assertIn(b"Publish this draft? (y/N)",wire.data)
    async def test_cursor_keys_not_cancel(self):
        wire=Wire();term=Terminal(wire)
        result=await server.read_line_custom(term,keyboard(b"test\x1b[Aing\r"),cancellable=True)
        self.assertEqual(result,"testing")
    async def test_board_line_mode_text_cancel(self):
        wire=Wire();term=Terminal(wire,cols=40,rows=16,profile="dumb")
        rd=keyboard(b"\r:cancel\rq\r");rd.line_mode=True;term.line_mode=True
        with patch("board.list_posts",return_value=[]),patch("board.post") as post:
            await server.show_board({"RESEARCH":SimpleNamespace(config={})},term,rd,"global",38,12)
        post.assert_not_called()
        self.assertIn(b"Draft discarded.",wire.data)
    async def test_next_and_previous_feed_results(self):
        sources=[Source("First story","https://example.org/1","One",opened=True),Source("Second story","https://example.org/2","Two",opened=True)]
        wire=Wire();term=Terminal(wire,cols=52,rows=24,profile="osborne")
        conf={"RESEARCH":SimpleNamespace(search=AsyncMock(return_value=sources))}
        await server.browse_web(conf,term,keyboard(b"\rnpqw"),"test query",50,20)
        self.assertIn(b"p/n:result",wire.data);raw=bytes(wire.data)
        self.assertGreater(raw.count(b"First story"),1);self.assertIn(b"Second story",raw)
        self.assertEqual(conf["RESEARCH"].search.await_count,1)
    async def test_weather_from_named_city(self):
        geo={"results":[{"name":"Berlin","country":"Germany","latitude":52.52,"longitude":13.4}]}
        data={"timezone":"Europe/Berlin","current":{"time":"2026-12-20T14:00","temperature_2m":4.3,"weather_code":3,"wind_speed_10m":10.2},"daily":{"time":["2026-12-20","2026-12-21"],"temperature_2m_min":[2,None],"temperature_2m_max":[6,5],"weather_code":[3,61],"precipitation_probability_max":[10,90]}}
        weather._cache.clear()
        with patch("weather_station.fetch",new=AsyncMock(side_effect=[(json.dumps(geo),weather.GEO),(json.dumps(data),weather.FORECAST)])) as f:
            wire=Wire();term=Terminal(wire,cols=40,rows=16,profile="dumb")
            await server.show_weather(term,keyboard(b"lq"),"Berlin",38,12)
        self.assertIn(b"Berlin, Germany",wire.data);self.assertIn(b"4.3 C",wire.data);self.assertIn(b"90%",wire.data)
        self.assertEqual(f.call_args_list[0].args[2]["name"],"Berlin")
        self.assertEqual(f.call_args_list[1].args[2]["latitude"],52.52)
    def test_observations_do_not_generate_extra_values(self):
        t=1797265800
        meta={"symbol":"NVDA","currency":"USD","instrumentType":"EQUITY","nic_interval":"1h"}
        lines=observation_lines([(meta,[(t,100.12345),(t+3600,110)])],"week",40)
        self.assertIn("UTC timestamps label provider bars."," ".join(lines))
        self.assertTrue(any("100.123" in line for line in lines));self.assertTrue(any("110" in line for line in lines))
        self.assertTrue(any("finance.yahoo.com/quote/NVDA/history/" in line for line in lines))
    async def test_pdf_page_menu_enter_sends_and_keeps_selection(self):
        source=Source("Paper","https://example.org/p.pdf","text",kind="paper",images=[("PDF page 1","pdf-page:1:https://example.org/p.pdf"),("PDF page 2","pdf-page:2:https://example.org/p.pdf")])
        term=Terminal(Wire());term.picture_mode="companion";term.picture_codec="robot36"
        with patch("server.show_picture",new=AsyncMock(return_value=False)) as pic:
            await server.browse_source({},term,keyboard(b"i\rjfqq"),source,78,20)
        self.assertEqual(pic.await_count,2);self.assertTrue(pic.call_args_list[0].kwargs["send"]);self.assertIn("pdf-page:2:",pic.call_args_list[1].args[2])
    async def test_random_wiki_query(self):
        from wiki_service import WikiService
        wiki=WikiService("en")
        with patch.object(wiki,"_query",new=AsyncMock(return_value={"query":{"random":[{"title":"Random article"}]}})) as call:
            self.assertEqual(await wiki.random(),["Random article"])
        self.assertEqual(call.call_args.kwargs["rnnamespace"],0)

    async def test_qwantz_and_other_public_comics(self):
        from stations import comic_search,_comic_cache
        _comic_cache.clear()
        source=Source("Dinosaur","http://www.qwantz.com/index.php?comic=1","caption",images=[("Published strip","http://www.qwantz.com/comics/comic2-1.png")])
        with patch("knowledge.read_feed",new=AsyncMock(return_value=[source])) as feed:
            rows=await comic_search("qwatz")
        self.assertEqual(feed.call_args.args[0],"https://qwantz.com/rssfeed.php")
        self.assertEqual(rows[0].images[0][1],"https://www.qwantz.com/comics/comic2-1.png")
        self.assertEqual(rows[0].kind,"comic")
