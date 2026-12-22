import unittest
from native_serial_check import frame_wire
from picture_receiver import decode_frame_packet
from cga_codec import decode_cga
from retro_mono import mono_payload

class NativeFixture(unittest.TestCase):
    def test_exact_cga_wire(self):
        codec,data=decode_frame_packet(frame_wire("cga"))
        self.assertEqual(codec,"cga")
        scale,pixels=decode_cga(data)
        self.assertEqual(scale,2)
        self.assertEqual(len(pixels),4000)
        self.assertEqual(list(pixels[:40]),[0]*10+[85]*10+[170]*10+[255]*10)
    def test_mono_wire(self):
        import binascii
        codec,data=decode_frame_packet(frame_wire("mono"))
        self.assertEqual(codec,"mono")
        self.assertEqual(data[:6],b"M1\x00\xa0\x00\x64")
        self.assertEqual(len(data),2008)
        self.assertEqual(int.from_bytes(data[6:8],"big"),binascii.crc_hqx(data[:6]+data[8:],0xffff))
