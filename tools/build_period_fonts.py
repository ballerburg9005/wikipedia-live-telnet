#!/usr/bin/env python3
"""Build actual MDA/CGA character ROM banks from licensed bitmap fonts."""
import argparse
import json
from pathlib import Path
import struct
import zipfile
from build_dual_font import bdf_rows

def fnt_glyphs(fon,expected_width,expected_height):
    def u16(data,o):return struct.unpack_from("<H",data,o)[0]
    def u32(data,o):return struct.unpack_from("<I",data,o)[0]
    ne=u32(fon,60)
    if fon[ne:ne+2]!=b"NE":raise ValueError("Expected Windows NE font")
    pos=ne+u16(fon,ne+0x24)
    shift=u16(fon,pos);pos+=2
    while (typ:=u16(fon,pos)):
        count=u16(fon,pos+2);pos+=8
        for _ in range(count):
            off=u16(fon,pos)<<shift;size=u16(fon,pos+2)<<shift;pos+=12
            if typ!=0x8008:continue
            data=fon[off:off+size]
            if (u16(data,0),u16(data,86),u16(data,88),data[95],data[96])!=(0x200,expected_width,expected_height,0,255):
                raise ValueError("Unexpected bitmap strike")
            # Windows FNT bitmap storage is byte-column-major. The first
            # 8 bits of each row are the character ROM; MDA hardware
            # produces its own ninth column for box drawing.
            result=[]
            for c in range(256):
                entry=118+c*4
                width,offset=struct.unpack_from("<HH",data,entry)
                if width!=expected_width or offset+((width+7)//8)*expected_height>len(data):
                    raise ValueError("Invalid glyph offset")
                result.append(list(data[offset:offset+expected_height]))
            return result
    raise ValueError("No matching font resource")

def rom(mda,cga):
    data=[0]*8192
    for i in range(256):
        rows=mda[i]+[0,0]
        data[i*8:i*8+8]=rows[:8]
        data[2048+i*8:2048+i*8+8]=rows[8:]
        data[6144+i*8:6144+i*8+8]=cga[i]
    return data

def shrink14(rows):
    # A custom CGA-height strike from the same Terminus glyph.
    # Combine adjacent scan rows so thin strokes are not dropped.
    out=[]
    for i in range(8):
        a,b=i*14//8,(i+1)*14//8
        val=0
        for row in rows[a:b]:val|=row
        out.append(val)
    return out

def build(pack,bdf,out):
    out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(pack) as z:
        prefix="fon - Bm (windows bitmap)/Bm437_IBM_"
        mda=fnt_glyphs(z.read(prefix+"MDA.FON"),9,14)
        cga=fnt_glyphs(z.read(prefix+"CGA.FON"),8,8)
        out.joinpath("oldschool-license.txt").write_bytes(z.read("LICENSE.TXT"))
    orig=rom(mda,cga)
    clean=bdf_rows(bdf.read_text())
    mda=[];cga=[]
    graphics={0x01:0x263a,0x02:0x263b,0x03:0x2665,0x04:0x2666,0x05:0x2663,0x06:0x2660,0x07:0x2022,0x08:0x25d8,0x09:0x25cb,0x0a:0x25d9,0x0b:0x2642,0x0c:0x2640,0x0d:0x266a,0x0e:0x266b,0x0f:0x263c,0x10:0x25ba,0x11:0x25c4,0x12:0x2195,0x13:0x203c,0x14:0xb6,0x15:0xa7,0x16:0x25ac,0x17:0x21a8,0x18:0x2191,0x19:0x2193,0x1a:0x2192,0x1b:0x2190,0x1c:0x221f,0x1d:0x2194,0x1e:0x25b2,0x1f:0x25bc,0x7f:0x2302}
    for i in range(256):
        cp=graphics.get(i,ord(bytes([i]).decode("cp437")))
        glyph=clean.get(cp,[0]*14)
        mda.append(glyph);cga.append(shrink14(glyph))
    for name,data in (("font-period-1219.json",orig),("font-clean-1219.json",rom(mda,cga))):
        out.joinpath(name).write_text(json.dumps({"bytes":data},separators=(",",":")))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("pack",type=Path);p.add_argument("bdf",type=Path);p.add_argument("out",type=Path)
    a=p.parse_args();build(a.pack,a.bdf,a.out)
