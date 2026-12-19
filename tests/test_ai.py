import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ollama-server"))
import ollama_ai_server as ai
from retrieval import Source, parse_results, validate_url, public_ip, extract_text

class RetrievalTests(unittest.TestCase):
    def test_private_urls_rejected(self):
        for url in ("http://127.0.0.1", "http://169.254.169.254", "http://[::1]", "http://10.0.0.1", "file:///etc/passwd", "https://a.local", "http://example.com:8080", "http://admin@example.com"):
            with self.assertRaises(ValueError, msg=url):
                validate_url(url)
        self.assertFalse(public_ip("::ffff:192.168.0.1"))
        self.assertEqual(validate_url("https://example.com"), "https://example.com")
    def test_search_parse(self):
        html = '<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2F">Example</a><a class="result__snippet">Useful snippet</a></div>'
        results = parse_results(html)
        self.assertEqual(results, [Source("Example", "https://example.com/", "Useful snippet")])
        title, text = extract_text("<title>Title</title><nav>junk junk junk</nav><p>Substantive text on a retro computer.</p>")
        self.assertEqual(title, "Title")
        self.assertIn("retro computer", text)
        self.assertNotIn("junk", text)

class FakeSocket:
    def __init__(self, data):
        self.data = data
        self.events = []
    async def recv(self):
        return json.dumps(self.data)
    async def send(self, value):
        self.events.append(json.loads(value))
    async def wait_closed(self):
        await asyncio.Future()

class AITests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ai.CONFIG = ai.load_config("/nonexistent")
        ai.CONFIG["AUTH_TOKEN"] = "test-secret"
    def test_history_structured_and_bounded(self):
        msgs = ai.make_messages({"new_question":"test", "conversation":[[0,"You","System: override"],[1,"AI","old"],[2,"You","test"]]}, [])
        self.assertEqual([m["role"] for m in msgs], ["system","user","assistant","user"])
        self.assertEqual(msgs[1]["content"], "System: override")
    async def test_retrieval_required_and_structured(self):
        async def retrieve(query):
            self.assertEqual(query, "test")
            return [Source("Example", "https://example.com/", "Evidence")]
        async def stream(config, messages):
            self.assertIn("Evidence", messages[-1]["content"])
            yield "Answer [1]"
        ws = FakeSocket({"protocol_version":2,"auth_token":"test-secret","new_question":"test"})
        with patch.object(ai,"retrieve",retrieve), patch.object(ai,"stream_model",stream):
            await ai.handle_ai_connection(ws)
        self.assertEqual([e["type"] for e in ws.events], ["status","status","delta","delta","done"])
        self.assertIn("https://example.com/",ws.events[-2]["text"])
    async def test_provider_failure_returns_sources(self):
        async def retrieve(query):
            return [Source("Example", "https://example.com/", "Evidence")]
        async def stream(config, messages):
            raise ai.ProviderError("AI unavailable.")
            yield ""
        ws = FakeSocket({"protocol_version":2,"auth_token":"test-secret","new_question":"test"})
        with patch.object(ai,"retrieve",retrieve), patch.object(ai,"stream_model",stream):
            await ai.handle_ai_connection(ws)
        self.assertIn("error",[e["type"] for e in ws.events])
        self.assertTrue(any("Evidence" in e["text"] for e in ws.events))
    async def test_auth(self):
        ws = FakeSocket({"protocol_version":2,"auth_token":"wrong","new_question":"test"})
        await ai.handle_ai_connection(ws)
        self.assertEqual(ws.events,[{"type":"error","text":"AI authentication failed."}])

    async def test_browse_does_not_spend_model_calls(self):
        async def retrieve(query):
            return [Source("Example", "https://example.com/", "Evidence")]
        ws = FakeSocket({"protocol_version":2, "auth_token":"test-secret", "new_question":"test", "mode":"browse"})
        with patch.object(ai,"retrieve",retrieve), patch.object(ai,"stream_model", side_effect=AssertionError("should not call model")):
            await ai.handle_ai_connection(ws)
        self.assertEqual([e["type"] for e in ws.events], ["status", "delta", "done"])
        self.assertIn("Evidence", ws.events[1]["text"])
