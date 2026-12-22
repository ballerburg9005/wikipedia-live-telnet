"""Exercise actual rendered screen state with pyte (VT100), and translate
a small documented VT52 control subset into its screen model.
This is terminal emulation, not a full Windows/Osborne system emulator.
"""
import asyncio
import re
import sys
import unittest
from unittest.mock import patch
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
        if self.profile.startswith("vt52"):
            text=re.sub(r"\x1bY(.)(.)",lambda m:f"\x1b[{ord(m[1])-31};{ord(m[2])-31}H",text)
            for old,new in {"\x1bH":"\x1b[H","\x1bJ":"\x1b[J","\x1bK":"\x1b[K","\x1bA":"\x1b[A","\x1bB":"\x1b[B","\x1bC":"\x1b[C"}.items():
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
                if profile in ("dumb","osborne"):
                    self.assertNotIn(b"\x1b",wire.raw)
                    self.assertNotIn(b"\x0c",wire.raw)
                    self.assertNotIn(b"\x1a",wire.raw)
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

    async def test_menu_repeated_arrows_on_native_and_mismatched_profiles(self):
        opts = ["AGI news", "Another article", "Third article"]
        for profile, cols, rows in [("ansi",80,24),("vt52",40,16),("ansi-redraw",52,24),("osborne",52,24),("dumb",40,16)]:
            with self.subTest(profile=profile):
                wire=ScreenWire(cols,rows,profile)
                term=Terminal(wire,profile=profile,cols=cols,rows=rows)
                choice=await server.select_option(opts,term,key_data(b"j\x1b[Bk\x1b[A\r\n"),term.body_rows,"")
                self.assertEqual(choice,0)
                screens=wire.snapshots
                for screen,index in zip(screens,[0,1,2,1,0] if term.can_position else [0,0]):
                    page="\n".join(screen)
                    self.assertIn(f"{index}. -> {opts[index]}",page)
                    self.assertIn("AGI news",page)
                    self.assertIn("Third article",page)
                    self.assertEqual(page.count("->"),1)
                self.assertNotIn(b"\x0c",wire.raw)
                if term.can_position:
                    # Subsequent selections each contain just two markers
                    # and three cursor addresses, never the content again.
                    self.assertEqual(wire.raw.count(b"AGI news"),1)
                    self.assertLess(len(wire.raw.split(b"q/w:exit")[-1]),150)
                else:
                    self.assertEqual(wire.raw.count(b"AGI news"),1)
                    # Rapid opposite movements cancel without a redundant repaint.

    async def test_known_ansi_client_selects_osborne_safely(self):
        class UrxvtWire(ScreenWire):
            def get_extra_info(self,name,default=None):
                return "rxvt-unicode-256color" if name=="TERM" else default
        wire=UrxvtWire(80,24,"ansi")
        term=Terminal(wire)
        with patch.object(server,"CONF",{"WELCOME_MSG":"Welcome"}):
            await server.configure_terminal(term,key_data(b"80x24\r\nosborne\r\nascii\r\nnone\r\n"),{"AI_ACTIVATED":False})
        self.assertEqual(term.profile,"ansi")
        self.assertEqual(await server.select_option(["First","Second"],term,key_data(b"j\r\n"),term.body_rows,""),1)
        self.assertNotIn(b"\x0c",wire.raw)
        self.assertIn("1. -> Second","\n".join(wire.screen.display))

    async def test_manual_redraw_recovers_page(self):
        wire=ScreenWire(52,24,"ansi")
        term=Terminal(wire,profile="ansi",cols=52,rows=24)
        self.assertEqual(await server.select_option(["First","Second"],term,key_data(b"jr\r\n"),term.body_rows,""),1)
        self.assertEqual(wire.raw.count(b"First"),2)
        self.assertIn("1. -> Second","\n".join(wire.screen.display))

    async def test_two_article_links_repeated_selection_incremental(self):
        for profile,cols,rows in [("ansi",80,24),("vt52",40,16),("osborne",52,24)]:
            with self.subTest(profile=profile):
                wire=ScreenWire(cols,rows,profile)
                term=Terminal(wire,profile=profile,cols=cols,rows=rows)
                lines=["[First] and [Second] are links."] + ["Keep this line visible."]*(term.body_rows-1)
                article=Article("Test","",["First","Second"])
                await server.paginate_article({"LANG":"en","AI_ACTIVATED":False},lines,term,key_data(b"j\x1b[Bkjq"),term.body_rows,term.width,lines,[],article=article)
                for snapshot,highlight in zip(wire.snapshots,[None,"<First>","<Second>","<First>","<Second>"] if term.can_position else [None,"<Second>"]):
                    page="\n".join(snapshot)
                    self.assertIn("Keep this line visible.",page)
                    if highlight:
                        self.assertIn(highlight,page)
                        self.assertEqual(page.count("<"),1)
                if term.can_position:
                    self.assertEqual(wire.raw.count(b"are links."),1)
                    self.assertLess(len(wire.raw.split(b"r:redraw")[-1]),180)
                else:
                    self.assertEqual(wire.raw.count(b"are links."),2)
