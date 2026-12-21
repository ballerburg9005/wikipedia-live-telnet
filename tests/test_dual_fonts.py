"""Both character-generator ROMs use the actual PCjs bank layout."""
import struct
import unittest
from build_period_fonts import fnt_glyphs, rom, shrink14


class DualFonts(unittest.TestCase):
    def test_rom_banks(self):
        mda=[[i]*14 for i in range(256)]
        cga=[[255-i]*8 for i in range(256)]
        data=rom(mda,cga)
        self.assertEqual(len(data),8192)
        for i in (0,65,196,255):
            self.assertEqual(data[i*8:i*8+8],mda[i][:8])
            self.assertEqual(data[2048+i*8:2048+i*8+8],mda[i][8:]+[0,0])
            self.assertEqual(data[6144+i*8:6144+i*8+8],cga[i])

    def test_derived_strike_keeps_all_scan_rows(self):
        for i in range(14):
            rows=[0]*14
            rows[i]=128
            result=shrink14(rows)
            self.assertEqual(len(result),8)
            self.assertIn(128,result)

    def test_fnt_column_major(self):
        # Minimal NE resource with 256 9x14 glyphs.
        fnt=bytearray(118+256*4+256*28)
        struct.pack_into("<H",fnt,0,0x200)
        struct.pack_into("<HH",fnt,86,9,14)
        fnt[95:97]=bytes([0,255])
        for i in range(256):
            off=118+256*4+i*28
            struct.pack_into("<HH",fnt,118+i*4,9,off)
            fnt[off:off+14]=bytes([i])*14
            fnt[off+14:off+28]=b"\x80"*14
        fon=bytearray(256)
        struct.pack_into("<I",fon,60,64)
        fon[64:66]=b"NE"
        struct.pack_into("<H",fon,64+0x24,64)
        struct.pack_into("<H",fon,128,0)
        struct.pack_into("<HH",fon,130,0x8008,1)
        struct.pack_into("<HH",fon,138,256,len(fnt))
        self.assertEqual(fnt_glyphs(fon+fnt,9,14)[196],[196]*14)
