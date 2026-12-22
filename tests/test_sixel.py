import io
import re
import unittest
from PIL import Image, ImageDraw
from sixel_codec import sixel_payload, sixel_pixels, SIZES
from media_station import run_worker, encode_station_picture
from terminal import Terminal
from test_gateway import Wire, keyboard
import server

def sample():
    im=Image.new("RGB",(320,240),"black")
    d=ImageDraw.Draw(im)
    d.rectangle((15,10,140,200),fill="white")
    d.ellipse((140,35,310,215),fill="white")
    out=io.BytesIO()
    im.save(out,format="PNG")
    return out.getvalue()

def decode_mtcp_model(payload):
    """Model the mTCP mode-6 parser: starts with zero bit mask, advances
    six rows per '-', and writes one-bit CGA columns. Not a DOS emulator."""
    assert payload.startswith("\x1bPq") and payload.endswith("\x1b\\")
    canvas=Image.new("1",(640,200))
    row=col=0
    ready=False
    data=payload[3:-2]
    for match in re.finditer(r"!(\d+)([?-~])|([?-~])|(-)",data):
        if match[4]:
            row+=6
            col=0
            ready=True
            continue
        count=int(match[1]) if match[1] else 1
        val=ord(match[2] or match[3])-63
        assert col+count<=640 and row+6<=200
        if ready:
            for x in range(col,col+count):
                for bit in range(6):
                    if val & (1<<bit):canvas.putpixel((x,row+bit),255)
        col+=count
    return canvas

class SixelTests(unittest.IsolatedAsyncioTestCase):
    def test_exact_native_raster(self):
        for size,(w,h) in SIZES.items():
            raw=sample()
            payload=sixel_payload(raw,size)
            self.assertRegex(payload,r"^\x1bPq(?:!(?:[0-9]+)[?-~]|[?-~]|-)+\x1b\\$")
            self.assertLessEqual(len(payload),22000)
            self.assertEqual(decode_mtcp_model(payload).crop((0,6,w,6+h)).tobytes(),
                             sixel_pixels(raw,size).tobytes())
    async def test_real_wire_and_opt_in(self):
        self.assertEqual(server.picture_choice("sixel"),("companion","sixel"))
        self.assertEqual(server.picture_choice("companion sixel"),("companion","sixel"))
        self.assertIsNone(server.picture_choice("capture sixel"))
        raw=sample()
        wire=Wire()
        term=Terminal(wire,profile="ansi")
        term.picture_mode="companion"
        term.picture_codec="sixel"
        await server.send_picture_frame(term,keyboard(b""),raw,78,"sixel",size="full")
        self.assertIn(sixel_payload(raw).encode("ascii"),wire.data)
        self.assertNotIn(b"BEGIN RNET",wire.data)
        term.picture_mode="off"
        wire.data.clear()
        await server.send_picture_frame(term,keyboard(b""),raw,78,"sixel")
        self.assertFalse(wire.data)
        reduced=await run_worker(raw,"image-tiny-sixel")
        with Image.open(io.BytesIO(reduced)) as im:
            self.assertLessEqual(im.width,160)
        self.assertEqual(encode_station_picture(raw,"sixel","full"),raw)

    def test_compuserve_rle_roundtrip(self):
        from sixel_codec import rle_payload,raster_pixels
        for size,w,h,mode in (("tiny",128,96,"M"),("full",256,192,"H"),("huge",256,192,"H")):
            raw=sample()
            payload=rle_payload(raw,size)
            self.assertTrue(payload.startswith("\x1bG"+mode))
            self.assertTrue(payload.endswith("\x1bGN"))
            color=0
            decoded=[]
            for ch in payload[3:-3]:
                self.assertTrue(32<=ord(ch)<=126)
                decoded.extend([color]*(ord(ch)-32))
                color=255-color
            self.assertEqual(len(decoded),w*h)
            self.assertEqual(decoded,list(raster_pixels(raw,w,h,1.2).get_flattened_data()))
        self.assertEqual(server.picture_choice("rle"),("companion","rle"))
        self.assertIsNone(server.picture_choice("capture rle"))
