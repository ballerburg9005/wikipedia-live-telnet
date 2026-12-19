"""Exercise actual rendered screen state with pyte (VT100), and translate
a small documented VT52 / Osborne control subset into its screen model.
This is terminal emulation, not a full Windows/Osborne system emulator.
"""
import asyncio
import sys
import unittest
from pathlib import Path
import pyte
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"telnet-server"))
from terminal import Terminal, Keyboard, read_key
from wiki_service import Article
import server

class ScreenWire:
    def __init__(self, cols, rows, profile):
        self.profile=profile
        self.screen=pyte.Screen(cols,rows)
        self.stream=pyte.Stream(self.screen)
        self.raw=bytearray()
        self.snapshots=[]
    def write(self, value):
        self.raw.extend(value)
        text=value.decode("ascii","replace")
        if self.profile=="vt52":
            for old,new in {"\x1bH":"\x1b[H","\x1bJ":"\x1b[J","\x1bK":"\x1b[K","\x1bA":"\x1b[A","\x1bB":"\x1b[B","\x1bC":"\x1b[C"}.items():
                text=text.replace(old,new)
        elif self.profile=="osborne":
            for old,new in {"\x1a":"\x1b[2J\x1b[H","\x0b":"\x1b[A","\x0c":"\x1b[C","\x1bT":"\x1b[K"}.items():
                text=text.replace(old,new)
        self.stream.feed(text)
    def is_closing(self): return False
    async def drain(self):
        self.snapshots.append(tuple(self.screen.display))
    def close(self): pass
    def get_extra_info(self,name,default=None): return default

def key_data(data):
    r=asyncio.StreamReader()
    r.feed_data(data)
    r.feed_eof()
    return Keyboard(r)

class EmulatedScreens(unittest.IsolatedAsyncioTestCase):
    async def test_no_scrollback_link_update_four_profiles(self):
        for profile,cols,rows in [("dumb",40,16),("osborne",52,24),("vt52",40,16),("ansi",80,24)]:
            with self.subTest(profile=profile):
                wire=ScreenWire(cols,rows,profile)
                term=Terminal(wire,profile=profile,cols=cols,rows=rows)
                lines=["[Osborne] is an early computer."]+[f"Line {i:02d}" for i in range(term.body_rows-1)]
                article=Article("Test", "\n".join(lines), ["Osborne"])
                await server.paginate_article({"LANG":"en","AI_ACTIVATED":False},lines,term,key_data(b"jq"),term.body_rows,term.width,lines,[],article=article)
                final="\n".join(wire.screen.display)
                self.assertIn("<Osborne>",final)
                self.assertIn("Line 00",final)
                self.assertIn("Page 1/1",final)
                if profile=="dumb":
                    self.assertNotIn(b"\x1b",wire.raw)
                elif profile=="osborne":
                    self.assertIn(b"\x1a",wire.raw)
                    self.assertNotIn(b"\x1b[",wire.raw)
                elif profile=="vt52":
                    self.assertNotIn(b"\x1b[",wire.raw)
                else:
                    self.assertEqual(wire.raw.count(b"\x1b[2J"),1)
    async def test_line_mode_consumes_enter(self):
        keys=key_data(b"l\r\nk\r\0" + b"12\r\n\r\nq\r\n")
        keys.line_mode=True
        self.assertEqual([await read_key(keys) for _ in range(7)],["l","k","1","2","\n","\n","q"])
    async def test_1200_baud_byte_budget(self):
        wire=ScreenWire(80,24,"ansi")
        term=Terminal(wire,profile="ansi",cols=80,rows=24)
        lines=["[Osborne] is an early computer."]+["data " * 12]*21
        article=Article("Test","",["Osborne"])
        await server.paginate_article({"LANG":"en","AI_ACTIVATED":False},lines,term,key_data(b"jq"),22,78,lines,[],article=article)
        self.assertEqual(wire.raw.count(b"\x1b[2J"),1)
        # At 1200 bps (roughly 120 bytes/s) changing selection is cheap.
        last_print=wire.raw.rfind(b"q/w:exit")
        update=wire.raw[last_print:]
        self.assertLess(len(update),100)
