import io
import sys
import unittest
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"telnet-server"),str(ROOT/"tools")]
from retro_mono import mono_payload
from picture_receiver import decode_frame_packet,decode_mono,mono_pbm
from media_station import frame_lines
from rnet_proxy import FrameFilter
from serial_bridge import frame_wire
class RetroMono(unittest.TestCase):
    def test_sizes_and_pixels(self):
        for size,w,h in [("tiny",80,50),("full",160,100),("huge",320,200)]:
            out=io.BytesIO()
            im=Image.new("L",(w,h),255)
            im.paste(0,(0,0,w//2,h));im.save(out,format="PNG")
            payload=mono_payload(out.getvalue(),size)
            self.assertEqual(decode_mono(payload),(w,h,(b"\xff"*(w//16)+b"\0"*(w//16))*h))
            self.assertTrue(mono_pbm(payload).startswith(f"P4\n{w} {h}\n".encode()))
            wire="\r\n".join(frame_lines(payload,32,"mono")).encode()
            self.assertEqual(decode_frame_packet(wire),("mono",payload))
            filt=FrameFilter(typed=True);events=[]
            for pos in range(0,len(wire),7):events.extend(filt.feed_events(wire[pos:pos+7]))
            self.assertIn(("picture",("mono",payload)),events)
            self.assertEqual(decode_frame_packet(frame_wire("mono",payload)),("mono",payload))
            broken=payload[:-1]+bytes([payload[-1]^1])
            with self.assertRaises(ValueError):decode_mono(broken)
            with self.assertRaises(ValueError):decode_frame_packet(frame_wire("mono",broken))
