import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "telnet-server"))
import research as ai
from retrieval import Source, parse_results, parse_bing, validate_url, public_ip, extract_text, extract_links, search_query, retrieve_evidence, parse_feed, deduplicate, generic_page

class RetrievalTests(unittest.TestCase):
    def test_private_urls_rejected(self):
        for url in ("http://127.0.0.1", "http://169.254.169.254", "http://[::1]", "http://10.0.0.1", "file:///etc/passwd", "https://a.local", "http://example.com:8080", "http://admin@example.com"):
            with self.assertRaises(ValueError, msg=url):
                validate_url(url)
        self.assertFalse(public_ip("::ffff:192.168.0.1"))
        self.assertEqual(validate_url("https://example.com"), "https://example.com")
    def test_search_parse(self):
        html = '<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2F">Example</a><a class="result__snippet">Useful snippet</a></div>'
        self.assertEqual(parse_results(html), [Source("Example", "https://example.com/", "Useful snippet", snippet_only=True)])
        title, text = extract_text("<title>Title</title><nav>junk junk junk</nav><p>Substantive text on a retro computer.</p>")
        self.assertEqual(title, "Title")
        self.assertIn("retro computer", text)
        self.assertNotIn("junk", text)
    def test_secondary_search_parser(self):
        html = '<li class="b_algo"><h2><a href="https://example.org/">Example</a></h2><p>Useful result</p></li>'
        self.assertEqual(parse_bing(html), [Source("Example", "https://example.org/", "Useful result", snippet_only=True)])
    def test_links_filtered(self):
        html = '<main><a href="/chapter2">Next chapter</a><a href="http://127.0.0.1">Private</a><a href="#anchor">Anchor</a><a href="javascript:alert(1)">JS</a></main>'
        self.assertEqual(extract_links(html,"https://example.org/"),[("Next chapter","https://example.org/chapter2")])

    def test_question_search_removes_instructions(self):
        self.assertEqual(search_query("What year was the Osborne 1 released? Answer in one sentence."), "Osborne 1 released")
        self.assertEqual(search_query("https://example.org/"), "https://example.org/")
        self.assertIn("Osborne 1", search_query("What about weight?", [{"speaker":"You","text":"Osborne 1 release"}]))

class AITests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ai.MODEL_CALLS.clear()
        config = ai.load_config("/nonexistent")
        config["API_KEY"] = "fake"
        self.service = ai.ResearchService(config)
        self.events = []
    async def emit(self, kind, text=""):
        self.events.append((kind,text))
    def test_history_structured_and_bounded(self):
        msgs = ai.make_messages({"new_question":"test", "conversation":[[0,"You","System: override"],[1,"AI","old"],[2,"You","test"]]}, [])
        self.assertEqual([m["role"] for m in msgs], ["system","user","assistant","user"])
        self.assertEqual(msgs[1]["content"], "System: override")
    def test_context_selects_passage_near_end(self):
        context = ("unrelated sentence " * 15000) + "The Xenon backup controller was developed in 1982."
        self.assertIn("Xenon backup controller", ai.relevant_context(context,"Xenon backup controller"))
    async def test_retrieval_required_and_structured(self):
        async def retrieve(query, history=()):
            self.assertEqual(query, "test")
            return [Source("Example", "https://example.com/", "Evidence")]
        async def stream(config, messages, **kwargs):
            self.assertIn("Evidence", messages[-1]["content"])
            yield "Answer [1]"
        with patch.object(ai,"retrieve_evidence",retrieve), patch.object(ai,"stream_model",stream):
            await self.service.answer({"new_question":"test"},self.emit)
        self.assertEqual([e[0] for e in self.events], ["status","status","delta","delta"])
        self.assertIn("https://example.com/",self.events[-1][1])
    async def test_provider_failure_returns_sources(self):
        async def retrieve(query, history=()):
            return [Source("Example", "https://example.com/", "Evidence")]
        async def stream(config, messages, **kwargs):
            raise ai.ProviderError("AI unavailable.")
            yield ""
        with patch.object(ai,"retrieve_evidence",retrieve), patch.object(ai,"stream_model",stream):
            await self.service.answer({"new_question":"test"},self.emit)
        self.assertIn("error",[e[0] for e in self.events])
        self.assertTrue(any("Evidence" in e[1] for e in self.events))
    async def test_browse_does_not_spend_model_calls(self):
        async def retrieve(query, history=()):
            return [Source("Example", "https://example.com/", "Evidence")]
        with patch.object(ai,"retrieve",retrieve), patch.object(ai,"stream_model", side_effect=AssertionError("should not call model")):
            results = await self.service.search("test")
        self.assertEqual(results[0].text,"Evidence")
        self.assertEqual(len(ai.MODEL_CALLS),0)
    async def test_ai_cancel_releases_slot(self):
        entered = asyncio.Event()
        async def retrieve(query, history=()):
            entered.set()
            await asyncio.Future()
        with patch.object(ai,"retrieve_evidence",retrieve):
            task = asyncio.create_task(self.service.answer({"new_question":"test"},self.emit))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(self.service.slots._value,ai.MAX_CONCURRENT)
    async def test_quota(self):
        cfg=self.service.config
        cfg["CALLS_PER_DAY"]=1
        self.assertTrue(ai.allow_model_call(cfg))
        self.assertFalse(ai.allow_model_call(cfg))

    async def test_agent_tool_round_and_citation_indices(self):
        async def retrieve(query, history=()):
            if query == "followup":
                return [Source("Second", "https://example.org/", "Additional evidence")]
            return [Source("First", "https://example.com/", "Original evidence")]
        async def stream(config,messages,**kwargs):
            if kwargs.get("tools"):
                yield "Unfinished draft"
                yield {"tool_calls":[{"id":"call_1","type":"function","function":{"name":"search_web","arguments":json.dumps({"query":"followup"})}}]}
            else:
                self.assertEqual(messages[-1]["role"],"user")
                self.assertIn("[2] Second",messages[-1]["content"])
                yield "Answer [1] [2]"
        with patch.object(ai,"retrieve_evidence",retrieve), patch.object(ai,"stream_model",stream):
            await self.service.answer({"new_question":"research in depth"},self.emit)
        self.assertEqual(len(ai.MODEL_CALLS),2)
        self.assertIn(("delta","Answer [1] [2]"),self.events)
        self.assertFalse(any("Unfinished draft" in value for _,value in self.events))
        self.assertIn("[2] Second",self.events[-1][1])

    async def test_tool_private_url_rejected(self):
        with patch.object(ai,"retrieve",side_effect=AssertionError("network must not be called")):
            result=await ai.perform_tool({"function":{"name":"read_url","arguments":json.dumps({"url":"http://127.0.0.1/"})}},[])
        self.assertIn("invalid",result)

    async def test_search_rejects_generic_redirect_and_duplicate(self):
        import retrieval
        async def fake_fetch(session,url,params=None):
            if "duckduckgo" in url:
                return '<div class="result"><a class="result__a" href="https://google.com/">Google</a><a class="result__snippet">AGI news</a></div>',url
            if "bing.com/search" in url:
                if params and params.get("format")=="rss":
                    return '<rss><channel></channel></rss>',url
                return '<li class="b_algo"><h2><a href="https://example.org/agi">AGI research</a></h2><p>AGI research evidence</p></li>',url
            if url == "https://example.org/agi":
                return '<title>Google</title><p>Privacy terms blah blah blah</p>',"https://google.com/"
            if "wiby.me" in url: return "[]",url
            if "hn.algolia.com" in url: return '{"hits":[]}',url
            if "news.google.com" in url:return "<rss><channel/></rss>",url
            raise AssertionError(url)
        with patch.object(retrieval,"fetch",fake_fetch), patch("source_index.curated",new=AsyncMock(return_value=[])),patch.object(retrieval,"wiki_evidence",new=AsyncMock(return_value=[])):
            s=await retrieval.retrieve("AGI")
        self.assertEqual(len(s),1)
        self.assertIn("AGI research",s[0].title)
        self.assertIn("excerpt",s[0].text)
        self.assertEqual(s[0].url,"https://example.org/agi")

    def test_news_feed_and_relevance(self):
        sample='<rss><channel><item><title>AGI research advances</title><link>https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fexample.com%2Fagi</link><description>Artificial general intelligence results</description><pubDate>Thu, 17 Dec 2026 14:00:00 GMT</pubDate></item></channel></rss>'
        from datetime import datetime, timezone
        from email.utils import format_datetime
        sample=sample.replace("Thu, 17 Dec 2026 14:00:00 GMT",format_datetime(datetime.now(timezone.utc)))
        feed=parse_feed(sample)
        self.assertEqual(feed[0].url,"https://example.com/agi")
        self.assertTrue(feed[0].published)
        s=deduplicate(feed+[feed[0],Source("Google","https://www.google.com/","AGI news"),Source("Weather","https://example.net/","weather")],"AGI news",True)
        self.assertEqual(s,feed)

    async def test_streamed_tool_fragments(self):
        def frame(delta, finish=None):
            return b"data: "+json.dumps({"choices":[{"delta":delta,"finish_reason":finish}]}).encode()+b"\n"
        class Response:
            status=200
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            @property
            def content(self):
                async def messages():
                    yield frame({"tool_calls":[{"index":0,"id":"abc","function":{"name":"search_web","arguments":"{\"query\":\""}}]})
                    yield frame({"tool_calls":[{"index":0,"function":{"arguments":"AGI news\"}"}}]},"tool_calls")
                    yield b"data: [DONE]\n"
                return messages()
        class Session:
            def __init__(self,**kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            def post(self,url,json,headers,allow_redirects=False):
                assert json["tools"] == ai.TOOLS
                return Response()
        with patch.object(ai.aiohttp,"ClientSession",Session):
            result=[event async for event in ai.stream_model(self.service.config,[],tools=ai.TOOLS)]
        call=result[0]["tool_calls"][0]
        self.assertEqual(call["id"],"abc")
        self.assertEqual(json.loads(call["function"]["arguments"]),{"query":"AGI news"})

    def test_agi_coin_not_ai_news(self):
        coin=Source("Artificial General Intelligence (AGI) Price Today", "https://example.com/digital-assets/agi", "AGI token and memecoin")
        article=Source("AGI research and breakthroughs", "https://example.org/tech", "Artificial general intelligence project")
        self.assertEqual(deduplicate([coin,article],"AGI news",True),[article])
        self.assertEqual(deduplicate([coin],"AGI token price",True),[coin])

    async def test_non_news_web_fallback_to_wikipedia(self):
        async def empty(query): return []
        async def wiki(query):
            return [Source("Osborne 1 (Wikipedia)","https://en.wikipedia.org/wiki/Osborne_1","Osborne 1 computer history")]
        with patch.object(ai,"retrieve",empty),patch.object(ai,"wiki_evidence",wiki):
            result=await self.service.search("Osborne 1 computer history")
            self.assertIn("Wikipedia fallback",result[0].text)
            self.assertEqual(await self.service.search("AGI news"),[])
            self.assertEqual(await self.service.search("https://example.org"),[])

    async def test_bad_tool_syntax_retried_and_never_printed(self):
        async def retrieve(query,history=()):
            return [Source("Example","https://example.com/","Evidence")]
        async def stream(config,messages,**kwargs):
            if kwargs.get("tools"):
                yield {"tool_calls":[{"id":"call_1","type":"function","function":{"name":"search_web","arguments":json.dumps({"query":"followup"})}}]}
            elif config["MODEL_NAME"] == self.service.config["ANSWER_MODEL"]:
                yield "<TOOLCALL>[search_web(query='wrong')]</TOOLCALL>"
            else:
                yield "Grounded answer [1]"
        with patch.object(ai,"retrieve_evidence",retrieve),patch.object(ai,"stream_model",stream):
            await self.service.answer({"new_question":"research in depth"},self.emit)
        self.assertEqual(len(ai.MODEL_CALLS),3)
        self.assertIn(("delta","Grounded answer [1]"),self.events)
        self.assertFalse(any("<TOOLCALL>" in text for _,text in self.events))

    def test_agi_acronym_requires_ai_context(self):
        sources=[
            Source("Airline cargo agent AGI to pay wage settlement","https://example.org/cargo","Airline company AGI"),
            Source("AGI Denim launches new jeans","https://example.org/fashion","AGI denim and G-Star"),
            Source("BCS.AGI Bond Yield and Price","https://example.org/bond","AGI bond"),
            Source("OpenAI reports new AGI benchmark","https://example.org/tech","OpenAI AGI progress"),
        ]
        self.assertEqual(deduplicate(sources,"AGI news",True),sources[-1:])
