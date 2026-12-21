"""The web graphics channel renders text before, and controls after, a frame."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"telnet-server"),str(ROOT/"tools")]
import server
from picture_receiver import decode_frame_packet
from rnet_proxy import FrameFilter
from retrieval import Source
from terminal import Terminal
from test_gateway import Wire,keyboard


def raster():
    b=io.BytesIO()
    Image.new("RGB",(80,60),"red").save(b,format="GIF")
    return b.getvalue()


class InlineReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_capability_is_explicit_and_graphics_opt_in(self):
        class BrowserWire(Wire):
            def get_extra_info(self,name,default=None):
                return "ANSI-NIC-WEB" if name=="TERM" else default
        for wire,expected in [(BrowserWire(),True),(Wire(),False)]:
            term=Terminal(wire)
            with patch("server.get_welcome_logo",return_value="NIC"):
                await server.configure_terminal(term,keyboard(b"40x16\ransi\rASCII\rcompanion robot36\r"),{"AI_ACTIVATED":False})
            self.assertEqual(term.inline_pictures,expected)
            self.assertEqual(term.picture_mode,"companion")
            self.assertEqual(term.picture_codec,"robot36")

    async def test_browser_restores_current_page_before_frame_then_footer(self):
        # Use actual web reader and image picker, no network retrieval.
        src=Source("Paper","https://example.test/article","\n".join(f"Observation {n:02}" for n in range(32)),images=[("Figure one","https://example.test/img")])
        for line_mode in (False,True):
            wire=Wire();term=Terminal(wire, profile="ansi", cols=40, rows=16)
            term.inline_pictures=True;term.picture_mode="companion";term.picture_codec="robot36"
            rd=keyboard(b"l\ri\rf\rq\r" if line_mode else b"lifq")
            rd.line_mode=term.line_mode=line_mode
            with patch("server.picture",new=AsyncMock(return_value=raster())):
                await server.browse_source({},term,rd,src,38,10,siblings=True)
            data=bytes(wire.data)
            start=data.index(b"BEGIN RNET-R36")
            end=data.index(b"END RNET-R36",start)+len(b"END RNET-R36")
            body=data[data.rfind(b"\x1b[2J\x1b[H",0,start):start]
            self.assertIn(b"Observation",body)
            self.assertNotIn(b"Page 2/",body)
            self.assertIn(b"Page 2/",data[end:])
            self.assertNotIn(b"Frame sent to companion",data[end:])
            self.assertNotIn(b"\x1b[2J",data[end:])
            self.assertEqual(decode_frame_packet(data[start:end]),("robot36",raster()))
            shown,pics=FrameFilter(typed=True,notice=b"").feed(data)
            self.assertEqual(len(pics),1)
            self.assertNotIn(b"BEGIN RNET",shown)

    async def test_native_wire_frame_and_capture_unchanged(self):
        for mode in ("companion","capture"):
            term=Terminal(Wire());term.picture_mode=mode;term.picture_codec="robot36"
            state={}
            await server.send_picture_frame(term,keyboard(b"\r"),raster(),78,"robot36",deferred=state)
            self.assertEqual(state,{})
            self.assertIn(b"END RNET-R36\r\n",term.writer.data)
            self.assertIn(b"Frame sent to companion" if mode=="companion" else b"Frame complete. Enter:back",term.writer.data)

    async def test_letter_only_navigation_and_number_entry(self):
        for profile in ("ansi","vt52","osborne","dumb"):
            for line_mode in (False,True):
                term=Terminal(Wire(),profile=profile,cols=40,rows=16)
                rd=keyboard(b"j\rk\rl\rh\r2\r" if line_mode else b"jklh2\r")
                rd.line_mode=term.line_mode=line_mode
                result=await server.select_option([f"Choice {i}" for i in range(24)],term,rd,10,"Test")
                self.assertEqual(result,2)
                rd=keyboard(b"l\rh\rw\r" if line_mode else b"lhw");rd.line_mode=line_mode
                self.assertTrue(await server.paginate([f"Line {i}" for i in range(20)],term,rd,10))
