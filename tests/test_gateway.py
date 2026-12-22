import asyncio
import unittest
import sys
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "telnet-server"), str(ROOT / "telnet-server")]
import server
from terminal import Terminal, Keyboard, detect_profile, read_key
from wiki_service import Article, WikiError
import telnetlib3

class Wire:
    def __init__(self):
        self.data = bytearray()
    def write(self, data):
        self.data.extend(data)
    def is_closing(self):
        return False
    async def drain(self):
        pass
    def close(self):
        pass
    def get_extra_info(self, name, default=None):
        return default

def keyboard(data):
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    return Keyboard(reader)

class TerminalTests(unittest.IsolatedAsyncioTestCase):
    async def test_profiles_and_encoding(self):
        for profile, expected in [("ansi", b"\x1b[2J\x1b[H"), ("vt52", b"\x1bH\x1bJ"), ("dumb", b"\r\n"*16)]:
            wire = Wire()
            term = Terminal(wire, profile=profile, cols=40, rows=16)
            term.clear()
            term.write("café\n☃\x1b[2J")
            self.assertTrue(wire.data.startswith(expected))
            self.assertIn(b"cafe\r\n?[2J", wire.data)
            if profile == "dumb":
                self.assertNotIn(b"\x1b", wire.data)
            self.assertLessEqual(term.body_rows+4, 16)
        wire = Wire()
        Terminal(wire, encoding="cp437").write("é")
        self.assertEqual(bytes(wire.data), b"\x82")
        self.assertEqual(detect_profile("VT52"), "vt52")
        self.assertEqual(detect_profile("unknown"), "dumb")
        self.assertEqual(detect_profile("xterm-256color"), "ansi")

    async def test_enter_and_arrow_keys(self):
        keys = keyboard(b"a\r\nb\r\0c\n\x1bA\x1b[B\x1bOCq")
        self.assertEqual([await read_key(keys) for _ in range(10)], ["a","\n","b","\n","c","\n","k","j","l","q"])
        keys = keyboard(b"\x1b")
        self.assertEqual(await read_key(keys), "\x1b")

    async def test_pager_navigation(self):
        for profile in ("dumb", "vt52", "ansi"):
            wire = Wire()
            term = Terminal(wire, profile=profile, cols=40, rows=16)
            result = await server.paginate([f"line{i:02}" for i in range(25)], term, keyboard(b"lh2\r\nq"), 10)
            self.assertFalse(result)
            for i in (0, 10):
                self.assertIn(f"line{i:02}".encode(), wire.data)
            if profile == "dumb":
                self.assertEqual(wire.data.count(b"Page "),2)
            if profile == "dumb":
                self.assertNotIn(b"\x1b", wire.data)
            elif profile == "vt52":
                self.assertNotIn(b"\x1b[", wire.data)

    async def test_toc_and_superquit(self):
        wire = Wire()
        term = Terminal(wire, cols=40, rows=16)
        opts = ["First", "Second"]
        self.assertEqual(await server.select_option(opts, term, keyboard(b"j\r\n"), 12, "", is_toc=True), 0)
        self.assertEqual(await server.select_option(opts, term, keyboard(b"2\r\0"), 12, "", is_toc=True), 1)
        self.assertEqual(await server.select_option(opts, term, keyboard(b"w"), 12, "", is_toc=True), "superquit")
        self.assertNotIn(b"\x1b", wire.data)

    async def test_article_link_and_back(self):
        class FakeWiki:
            def __init__(self, lang): pass
            async def page(self, title):
                return Article(title, "Linked article text", [])
        wire = Wire()
        term = Terminal(wire, cols=40, rows=16)
        article = Article("Start", "[Other] body", ["Other"])
        with patch.object(server, "WikiService", FakeWiki):
            outcome = await server.paginate_article({"LANG": "en", "AI_ACTIVATED": False},
                ["[Other] body"], term, keyboard(b"j\r\nqq"), 12, 38, ["[Other] body"], [],
                page_title="Start", article=article)
        self.assertFalse(outcome)
        self.assertIn(b"<Other>", wire.data)
        self.assertIn(b"Linked article text", wire.data)
        self.assertNotIn(b"\x1b", wire.data)

class TCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        class FakeWiki:
            def __init__(self, lang): pass
            async def search(self, query):
                if query == "fail":
                    raise WikiError("unavailable")
                return ["Test article"]
            async def page(self, title):
                return Article(title, "This is the first line.\n\n== History ==\nA second line.", [])
        self.mock = patch.object(server, "WikiService", FakeWiki)
        self.mock.start()
        server.CONF = server.load_config("/nonexistent")
        server.CONF.update({"CAPTCHA_DISABLED": True, "AI_ACTIVATED": False, "WELCOME_MSG": "WELCOME"})
        self.listener = await telnetlib3.create_server(host="127.0.0.1", port=0, shell=server.shell,
            encoding=False, connect_maxwait=0.15)
        self.port = self.listener.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.listener.close()
        await self.listener.wait_closed()
        self.mock.stop()

    async def test_raw_legacy_then_modern(self):
        for profile in ("dumb", "vt52", "ansi", "osborne", "dumb-line"):
            reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
            async def until(text):
                return await asyncio.wait_for(reader.readuntil(text), 4)
            async def send(data):
                writer.write(data)
                await writer.drain()
            await until(b"Terminal size")
            await send(b"40x16\r\n")
            await until(b"Terminal type")
            await send(profile.encode()+b"\r\0")
            await until(b"Character set")
            await send(b"ASCII\r\n")
            await until(b"Graphics channel")
            await send(b"none\r\n")
            await until(b"Wiki> ")
            await send(b"fail\r\n")
            self.assertIn(b"temporarily unavailable", await until(b"Wiki> "))
            await send(b"test\r\n")
            listing = await until(b"Enter:go")
            self.assertIn(b"History", listing)
            if profile.startswith("dumb"):
                self.assertNotIn(b"\x1b", listing)
            if profile == "vt52":
                self.assertIn(b"\x1bH\x1bJ", listing)
            if profile == "ansi":
                self.assertIn(b"\x1b[2J\x1b[H", listing)
            await send(b"\r\n")
            article = await until(b"s/d/f:find")
            self.assertIn(b"first line", article)
            await send(b"q\r\n" if profile.endswith("-line") else b"q")
            await until(b"Wiki> ")
            await send(b":quit\r\n")
            await until(b"Goodbye!")
            writer.close()
            await writer.wait_closed()

class AIClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_in_process_round_trip(self):
        class FakeResearch:
            async def answer(self, data, emit):
                self_data = data["new_question"]
                await emit("status", "Searching")
                await emit("delta", "Source body " + self_data)
        wire = Wire()
        term = Terminal(wire, profile="dumb", cols=40, rows=16)
        raw = asyncio.StreamReader()
        text, canceled, superquit = await server.stream_ai_with_spinner_and_interrupts(
            {"RESEARCH": FakeResearch()}, "query", "", 0, "id", [], term, Keyboard(raw), 38)
        self.assertFalse(canceled)
        self.assertFalse(superquit)
        self.assertEqual(text, "Source body query")
        self.assertNotIn(b"\x1b", wire.data)
        self.assertNotIn("Searching", text)

    async def test_web_navigation(self):
        from retrieval import Source
        class FakeResearch:
            async def search(self, query):
                if query == "https://example.org/next":
                    return [Source("Next", query, "Next page content")]
                return [Source("Example", "https://example.org", "Page content", [("Next link","https://example.org/next")])]
        wire = Wire()
        term = Terminal(wire, profile="dumb", cols=40, rows=16)
        result = await server.browse_web({"RESEARCH": FakeResearch()}, term, keyboard(b"\r\n\r\n\r\nqqq"), "query", 38, 12)
        self.assertFalse(result)
        self.assertIn(b"Next page content",wire.data)

class LayoutTests(unittest.IsolatedAsyncioTestCase):
    def test_links_kept_atomic_with_word_boundaries(self):
        lines = server.wrap_content("This is a sentence about microcomputer and computer history.", 20, ["computer", "computer history"])
        self.assertIn("[computer history].", lines)
        self.assertTrue(all(len(line) <= 20 for line in lines))
        self.assertIn("microcomputer", " ".join(lines))
        self.assertNotIn("micro[computer]", " ".join(lines))

    async def test_modern_updates_only_brackets(self):
        wire = Wire()
        term = Terminal(wire, profile="ansi", cols=80, rows=24)
        article = Article("Start", "[Other] body", ["Other"])
        outcome = await server.paginate_article({"LANG":"en","AI_ACTIVATED":False},
            ["[Other] body"], term, keyboard(b"jjq"), 22, 78, ["[Other] body"], [], article=article)
        self.assertFalse(outcome)
        self.assertEqual(wire.data.count(b"[Other] body"), 1)
        self.assertEqual(wire.data.count(b"\x1b[2J\x1b[H"), 1)
        self.assertIn(b"<\x1b[1;7H>", wire.data)
