import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "telnet-server"))
import multivac as ai
from retrieval import Source, parse_results, parse_bing, validate_url, public_ip, extract_text, extract_links, search_query, retrieve_evidence

class RetrievalTests(unittest.TestCase):
    def test_private_urls_rejected(self):
        for url in ("http://127.0.0.1", "http://169.254.169.254", "http://[::1]", "http://10.0.0.1", "file:///etc/passwd", "https://a.local", "http://example.com:8080", "http://admin@example.com"):
            with self.assertRaises(ValueError, msg=url):
                validate_url(url)
        self.assertFalse(public_ip("::ffff:192.168.0.1"))
        self.assertEqual(validate_url("https://example.com"), "https://example.com")
    def test_search_parse(self):
        html = '<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2F">Example</a><a class="result__snippet">Useful snippet</a></div>'
        self.assertEqual(parse_results(html), [Source("Example", "https://example.com/", "Useful snippet")])
        title, text = extract_text("<title>Title</title><nav>junk junk junk</nav><p>Substantive text on a retro computer.</p>")
        self.assertEqual(title, "Title")
        self.assertIn("retro computer", text)
        self.assertNotIn("junk", text)
    def test_secondary_search_parser(self):
        html = '<li class="b_algo"><h2><a href="https://example.org/">Example</a></h2><p>Useful result</p></li>'
        self.assertEqual(parse_bing(html), [Source("Example", "https://example.org/", "Useful result")])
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
        self.service = ai.Multivac(config)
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
        async def stream(config, messages):
            self.assertIn("Evidence", messages[-1]["content"])
            yield "Answer [1]"
        with patch.object(ai,"retrieve_evidence",retrieve), patch.object(ai,"stream_model",stream):
            await self.service.answer({"new_question":"test"},self.emit)
        self.assertEqual([e[0] for e in self.events], ["status","status","delta","delta"])
        self.assertIn("https://example.com/",self.events[-1][1])
    async def test_provider_failure_returns_sources(self):
        async def retrieve(query, history=()):
            return [Source("Example", "https://example.com/", "Evidence")]
        async def stream(config, messages):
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
