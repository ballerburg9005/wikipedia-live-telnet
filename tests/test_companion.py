import asyncio
import base64
import hashlib
import io
import json
import sys
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch, AsyncMock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'telnet-server'),str(ROOT/'tools')]
from picture_receiver import decode_frame,decode_frame_bytes,BEGIN,END,MAX_FRAME
from rnet_proxy import FrameFilter,PictureStore,monitor_handler
from http.server import ThreadingHTTPServer
from media_station import frame_lines,run_worker
from test_gateway import Wire,keyboard
from terminal import Terminal
import server
import research
from retrieval import Source

# JPEG-shaped bytes for wire tests; worker test below creates real JPEGs.
JPEG=b'\xff\xd8'+bytes(range(128))*4+b'\xff\xd9'
FRAME=b'\r\n'.join(x.encode() for x in frame_lines(JPEG,18))

class CompanionTests(unittest.IsolatedAsyncioTestCase):
    def test_single_byte_fragmentation_and_telnet_iac(self):
        filt=FrameFilter();shown=b'';received=[]
        data=b'\xff\xfd\x18Welcome\r\n'+FRAME+b'\r\nFrame complete. Enter:back '
        for byte in data:
            v,j=filt.feed(bytes([byte]));shown+=v;received.extend(j)
        shown+=filt.flush()
        self.assertEqual(received,[JPEG]);self.assertEqual(shown,b'\xff\xfd\x18Welcome\r\n[Picture received on companion display]\r\nFrame complete. Enter:back ')
    def test_multiple_frames_and_corrupt_frame(self):
        filt=FrameFilter();bad=FRAME.replace(hashlib.sha256(JPEG).hexdigest().encode(),b'0'*64)
        visible,images=filt.feed(b'abc'+bad+b'def'+FRAME+b'xyz'+FRAME+b'end')
        self.assertEqual(images,[JPEG,JPEG]);self.assertIn(bad,visible);self.assertTrue(visible.endswith(b'end'))
    def test_interrupted_frame_recovery(self):
        filt=FrameFilter();v,images=filt.feed(FRAME[:100]+FRAME)
        self.assertEqual(images,[JPEG]);self.assertTrue(v.startswith(FRAME[:100]))
        v,images=filt.feed(BEGIN+b'0'*MAX_FRAME);self.assertFalse(images);self.assertGreater(len(v),MAX_FRAME)
        v,images=filt.feed(b'Prompt> ');self.assertEqual(v,b'Prompt> ')
        v,images=filt.feed(BEGIN+b'broken');self.assertEqual(v,b'');self.assertEqual(filt.flush(),BEGIN+b'broken')
    def test_plain_text_no_frame_loss(self):
        filt=FrameFilter();message=b'\xff\xfa\x18ABC\xff\xf0BEGIN RNET-JPE\r\nLiteral text';out=b''
        for byte in message:out+=filt.feed(bytes([byte]))[0]
        self.assertEqual(out+filt.flush(),message)
    def test_log_decoder_and_wrapped_header(self):
        self.assertEqual(decode_frame(b'old frame\r\n'+FRAME+b'\r\n'+BEGIN+b'incomplete'),JPEG)
        header,rest=FRAME.split(b'\r\n',1);header=header[:40]+b'\r\n'+header[40:]
        self.assertEqual(decode_frame_bytes(header+b'\r\n'+rest),JPEG)
        with self.assertRaises(ValueError):decode_frame_bytes(FRAME.replace(b'END RNET-JPEG',b'END BROKEN'))
    async def test_tiny_picture(self):
        from PIL import Image
        image=io.BytesIO();Image.effect_noise((400,300),100).convert('RGB').save(image,format='PNG')
        jpeg=await run_worker(image.getvalue(),'image-tiny')
        self.assertLessEqual(len(jpeg),3000)
        with Image.open(io.BytesIO(jpeg)) as im:self.assertLessEqual(im.width,80);self.assertLessEqual(im.height,60)
        self.assertEqual(decode_frame('\n'.join(frame_lines(jpeg))),jpeg)
    def test_monitor_routes_and_sequence(self):
        store=PictureStore();old=store.new(JPEG,True);new=store.new(JPEG,True);store.audio(old,b'old');self.assertIsNone(store.snapshot()[2]);store.audio(new,b'new')
        app=ThreadingHTTPServer(('127.0.0.1',0),monitor_handler(store));thread=threading.Thread(target=app.serve_forever,daemon=True);thread.start()
        try:
            base='http://127.0.0.1:'+str(app.server_address[1]);read=lambda p:urllib.request.urlopen(base+p,timeout=3).read()
            self.assertEqual(read('/picture.jpg'),JPEG);self.assertEqual(read('/robot36.wav'),b'new');self.assertTrue(json.loads(read('/status'))['audio']);self.assertIn(b'PICTURE RECEIVER',read('/'))
            with self.assertRaises(urllib.error.HTTPError):read('/../../etc/passwd')
        finally:app.shutdown();app.server_close();thread.join(timeout=2)
    async def test_ai_source_navigation(self):
        reply='Answer [1]\n\nSources:\n[1] Example — https://example.org/page\n[2] Bad — http://127.0.0.1/'
        self.assertEqual(server.answer_sources(reply),[('Example','https://example.org/page')])
        wire=Wire();term=Terminal(wire,cols=80,rows=24,profile='dumb')
        with patch('server.stream_ai_with_spinner_and_interrupts',new=AsyncMock(return_value=(reply,False,False))),patch('server.browse_web',new=AsyncMock(return_value=False)) as web:
            result=await server.show_ai_conversation_overlay({},term,keyboard(b's\r\nq'),'',0,'x',78,20,initial_question='first')
        self.assertFalse(result);self.assertEqual(web.await_args.args[3],'https://example.org/page')
    async def test_rate_limit_cooldown_and_evidence(self):
        config=research.load_config('/nonexistent');config['API_KEY']='fake';service=research.ResearchService(config);events=[];research.MODEL_CALLS.clear()
        async def emit(k,t=''):events.append((k,t))
        async def stream(*args,**kwargs):raise research.RateLimitedError('90');yield ''
        evidence=Source('Test','https://example.org/','Unrelated introduction. A second sentence. Quantum error correction protects information from certain errors.')
        with patch.object(research,'retrieve_evidence',new=AsyncMock(return_value=[evidence])),patch.object(research,'stream_model',side_effect=stream) as model:
            await service.answer({'new_question':'quantum error correction'},emit);await service.answer({'new_question':'quantum error correction'},emit)
            self.assertEqual(model.call_count,1);self.assertTrue(any('cooling down' in t for _,t in events));self.assertTrue(any('Quantum error correction protects' in t for _,t in events));self.assertTrue(any('https://example.org/' in t for _,t in events))
