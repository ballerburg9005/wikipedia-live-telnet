import io
import unittest
from unittest.mock import AsyncMock, patch
from PIL import Image
from media_station import run_worker, frame_lines
from picture_receiver import decode_frame_packet
from rnet_proxy import FrameFilter
from retrieval import Source,deduplicate,parse_lite,parse_wiby
from source_index import parse_hn
from terminal import Terminal
from test_gateway import Wire,keyboard
import server
from web_demo import Setup
from stations import library_search

class NicTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_wire_encodings(self):
        image=io.BytesIO();Image.effect_noise((400,300),80).convert("RGB").save(image,format="PNG")
        for codec in ("jpeg","gif","pcx","robot36"):
            for kind in ("image","image-tiny"):
                data=await run_worker(image.getvalue(),kind+("-"+codec if codec!="jpeg" else ""))
                self.assertLessEqual(len(data),3000 if kind.endswith("tiny") else 12000)
                with Image.open(io.BytesIO(data)) as decoded:
                    self.assertLessEqual(decoded.width,80 if kind.endswith("tiny") else 160)
                    self.assertEqual(decoded.format,{"jpeg":"JPEG","gif":"GIF","pcx":"PCX","robot36":"GIF"}[codec])
                frame="\r\n".join(frame_lines(data,30,codec)).encode()
                self.assertEqual(decode_frame_packet(frame),(codec,data))
                filt=FrameFilter(typed=True);received=[];visible=b""
                for i in range(0,len(frame),7):
                    v,r=filt.feed(frame[i:i+7]);visible+=v;received.extend(r)
                self.assertEqual(received,[(codec,data)])
                self.assertIn(b"companion display",visible)
    async def test_shortcut_and_modes(self):
        terminal=Terminal(Wire(),cols=80,rows=24,profile="ansi")
        result=await server.select_option(["one","two"],terminal,keyboard(b"jf"),20,"Images",action_keys=("f","t"))
        self.assertEqual(result,("f",1))
        for mode,expected in [("none",b":pictures off\r\n"),("robot36",b":pictures companion robot36\r\n")]:
            setup=Setup(codec=mode)
            for x in (b"Terminal size [80x24]: ",b"Terminal type [ansi]: ",b"Character set [ASCII]: "): setup.feed(x)
            self.assertEqual(setup.feed(b"Wiki> "),expected)
    def test_preferred_only_when_relevant(self):
        preferred=Source("AI research","https://metr.org/blog/ai","AI evaluations",priority=5)
        irrelevant=Source("Cats","https://earthsky.org/cats","cats",priority=100)
        regular=Source("AI research news","https://example.org/news","AI evaluations")
        self.assertEqual(deduplicate([regular,irrelevant,preferred],"AI research")[0],preferred)
        self.assertNotIn(irrelevant,deduplicate([regular,irrelevant,preferred],"AI research"))
        self.assertEqual(parse_lite('<table><tr><td><a class="result-link" href="https://example.org/one">Example</a></td></tr><tr><td class="result-snippet">Details</td></tr></table>')[0].text,"Details")
        self.assertEqual(parse_wiby('[{"Title":"Calculator &amp; repair","URL":"https://example.org/repair","Snippet":"Repair guide"}]')[0].title,"Calculator & repair")
        self.assertEqual(parse_hn('{"hits":[{"objectID":"123","title":"Osborne","url":"https://example.org/osborne"}]}')[0].links[0][1],"https://news.ycombinator.com/item?id=123")
    async def test_library_direct(self):
        with patch("stations.original_archive",new=AsyncMock(return_value=[])) as original:
            await library_search("cs.stackexchange.com_live","Turing")
            original.assert_awaited_once_with("cs.stackexchange.com_live","Turing")
