import asyncio,io,unittest,random
from PIL import Image,ImageDraw
from cga_codec import cga_payload,decode_cga,packbits
from media_station import frame_lines,encode_station_picture,run_worker
from picture_receiver import decode_frame_packet,cga_png
from rnet_proxy import FrameFilter

class CGA(unittest.IsolatedAsyncioTestCase):
    def image(self):
        im=Image.new("RGB",(320,240),"black");d=ImageDraw.Draw(im)
        d.rectangle((0,0,100,239),fill=(85,255,255));d.rectangle((101,0,200,239),fill=(255,85,255));d.rectangle((201,0,319,239),fill="white")
        out=io.BytesIO();im.save(out,format="PNG");return out.getvalue()
    async def test_codec_and_worker(self):
        source=self.image()
        for size,scale in (("tiny",2),("frame",1),("full",1),("huge",1)):
            payload=cga_payload(source,size)
            got,pixels=decode_cga(payload)
            self.assertEqual(got,scale);self.assertEqual(len(pixels),16000//scale**2)
            self.assertLess(len(payload),len(pixels))
            if size!="frame":self.assertEqual(encode_station_picture(source,"cga",size),source)
            wire=("\r\n".join(frame_lines(payload,64,"cga"))+"\r\n").encode()
            self.assertEqual(decode_frame_packet(wire),("cga",payload))
            filt=FrameFilter(typed=True,announce=True)
            events=[]
            for i in range(0,len(wire),23):events+=filt.feed_events(wire[i:i+23])
            self.assertIn(("picture_start",("CGA",len(payload))),events)
            self.assertIn(("picture",("cga",payload)),events)
            with Image.open(io.BytesIO(cga_png(payload))) as im:self.assertEqual(im.size,(320,200))
            bad=bytearray(payload);bad[4]^=1
            with self.assertRaises(ValueError):decode_cga(bad)
        with Image.open(io.BytesIO(await run_worker(source,"image-tiny-cga"))) as reduced:
            self.assertEqual(reduced.size,(160,120))
        self.assertTrue((await run_worker(source,"image-huge-cga")).startswith(b"\x89PNG"))
    def test_native_chart_exact_palette_and_frame_resolution(self):
        from stations import market_picture
        import time
        now=int(time.time())
        source=market_picture([({"symbol":"BTC-USD","currency":"USD"}, [(now-86400*i,100+i) for i in range(6,-1,-1)])],"week","frame","cga")
        with Image.open(io.BytesIO(source)) as im:
            self.assertEqual(im.size,(320,200))
            self.assertTrue(all(c in ((0,0,0),(85,255,255),(255,85,255),(255,255,255)) for _,c in im.getcolors(5)))
        scale,packed=decode_cga(cga_payload(source,"frame"))
        self.assertEqual(scale,1)
        self.assertEqual(len(packed),16000)
        tiny=market_picture([({"symbol":"BTC-USD","currency":"USD"}, [(now-86400*i,100+i) for i in range(6,-1,-1)])],"week","tiny","cga")
        with Image.open(io.BytesIO(tiny)) as im:
            self.assertEqual(im.size,(160,100))
        small=cga_payload(tiny,"tiny")
        self.assertEqual(decode_cga(small)[0],2)
        self.assertLessEqual(len(small),4006)
        self.assertLess(len(small),len(cga_payload(source,"frame")))
    def test_compression_boundaries(self):
        import binascii
        rand=random.Random(2)
        for raw in (bytes([5])*16000, bytes(rand.randrange(256) for _ in range(16000)),(b"ABCCCCD"*2286)[:16000]):
            b=packbits(raw);flag=int(len(b)<len(raw));head=b"C1"+bytes((1,flag))
            crc=binascii.crc_hqx(raw,binascii.crc_hqx(head,0xffff))
            self.assertEqual(decode_cga(head+crc.to_bytes(2,"big")+(b if flag else raw)),(1,raw))
