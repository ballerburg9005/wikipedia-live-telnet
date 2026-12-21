"""Adaptive WebP: accurate graphic pixels, bounded photos, checked wire format."""
import io
import unittest
from PIL import Image, ImageDraw
from media_station import run_worker, frame_lines, encode_station_picture, tiny_picture
from picture_receiver import decode_frame_packet, valid_webp
from rnet_proxy import FrameFilter, PictureStore
from split_link import frame_wire
from webp_codec import encode_webp


class WebPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        image = Image.new("RGB",(640,480),"#101a16")
        draw = ImageDraw.Draw(image)
        for x in range(40,640,80):
            draw.line((x,30,x,440),fill="#354b3c",width=2)
        draw.line([(40,200),(80,140),(200,300),(320,140),(600,50)],fill="#21dfff",width=4)
        draw.text((10,5),"BTC vs NVDA | actual observations",fill="white")
        self.image = image
        self.raw = io.BytesIO()
        image.save(self.raw,"PNG")

    async def test_flat_graphic_lossless_and_smaller_than_jpeg(self):
        payload=encode_station_picture(self.raw.getvalue(),"webp","huge")
        jpg=encode_station_picture(self.raw.getvalue(),"jpeg","huge")
        self.assertLess(len(payload),len(jpg))
        self.assertEqual(payload[12:16],b"VP8L")
        self.assertEqual(Image.open(io.BytesIO(payload)).convert("RGB").tobytes(),self.image.tobytes())
        frame=frame_wire("webp",payload)
        self.assertEqual(decode_frame_packet(frame),("webp",payload))
        f=FrameFilter(typed=True)
        results=[]
        for i in range(0,len(frame),23):
            _,pictures=f.feed(frame[i:i+23]);results+=pictures
        self.assertEqual(results,[("webp",payload)])
        store=PictureStore();store.new(payload,False,"webp")
        self.assertEqual(store.snapshot_media()[-1],"image/webp")
        print(f"Flat 640x480 fixture: WebP {len(payload)} B vs JPEG {len(jpg)} B; exact pixels")
        for invalid in (payload[:-1],payload[:4]+b"\x00"*4+payload[8:]):
            self.assertFalse(valid_webp(invalid))
            with self.assertRaises(ValueError):
                decode_frame_packet("\r\n".join(frame_lines(invalid,codec="webp")).encode())

    def test_receive_start_once_and_failure(self):
        payload=encode_webp(self.image,48000,graphics=True)
        raw=frame_wire("webp",payload)
        header,body=raw.split(b"\r\n",1)
        f=FrameFilter(typed=True,announce=True,drop_invalid=True)
        self.assertEqual(f.feed_events(header[:12]),[])
        self.assertEqual(f.feed_events(header[12:]+b"\r\n"),[("picture_start",("WEBP",len(payload)))])
        self.assertEqual(f.feed_events(body[:20]),[])
        tail=f.feed_events(body[20:])
        self.assertIn(("picture",( "webp",payload)),tail)
        self.assertFalse(f.frame_announced)
        corrupted=raw.replace(header.split()[-1],b"0"*64,1)
        events=f.feed_events(corrupted)
        self.assertIn(("picture_start",("WEBP",len(payload))),events)
        self.assertIn(("picture_error",None),events)
        self.assertFalse(f.frame_announced)

    async def test_source_resolution_and_reencoding(self):
        for kind,budget,dimensions in [("image-tiny-webp",3000,(80,60)),("image-web-webp",20000,(320,240)),("image-web-huge-webp",48000,(640,480))]:
            data=await run_worker(self.raw.getvalue(),kind)
            self.assertTrue(valid_webp(data))
            self.assertLessEqual(len(data),budget)
            self.assertEqual(Image.open(io.BytesIO(data)).size,dimensions)
        tiny=await tiny_picture(data,"webp")
        self.assertTrue(valid_webp(tiny))
        noise=Image.effect_noise((320,240),100).convert("RGB")
        noise_buf=io.BytesIO();noise.save(noise_buf,"PNG")
        compressed=await run_worker(noise_buf.getvalue(),"image-web-webp")
        self.assertIsNotNone(compressed)
        self.assertLessEqual(len(compressed),20000)
        self.assertTrue(valid_webp(compressed))

    def test_outsize_rejected(self):
        buf=io.BytesIO()
        Image.new("RGB",(641,480)).save(buf,"WEBP",lossless=True)
        self.assertFalse(valid_webp(buf.getvalue()))
