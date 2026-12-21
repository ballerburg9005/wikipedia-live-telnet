#!/usr/bin/env python3
"""Build a PCjs CGA/MDA ROM from open fonts; no IBM ROM required."""
import argparse
import json
from pathlib import Path
import re

def bdf_rows(text):
    rows={}
    for glyph in text.split("STARTCHAR ")[1:]:
        encoding=re.search(r"^ENCODING (\d+)$",glyph,re.M)
        bbx=re.search(r"^BBX 8 14 0 -2$",glyph,re.M)
        bitmap=re.search(r"^BITMAP\n((?:[0-9A-Fa-f]{2}\n){14})ENDCHAR",glyph,re.M)
        if encoding and bbx and bitmap:
            rows[int(encoding[1])]=[int(line,16) for line in bitmap[1].splitlines()]
    if not all(c in rows for c in range(32,127)):
        raise ValueError("Missing basic 8x14 BDF characters")
    return rows

def make_rom(cga_header,mda_bdf):
    cga=[list(map(lambda x:int(x,16),re.findall(r"0x[0-9A-Fa-f]{2}",line.split("//")[0])))
         for line in cga_header.splitlines() if "{ 0x" in line or "{0x" in line]
    if len(cga)!=128 or any(len(row)!=8 for row in cga):
        raise ValueError("Unexpected 8x8 font layout")
    mda=bdf_rows(mda_bdf);rom=[0]*8192
    for i in range(256):
        unicode_cp=ord(bytes([i]).decode("cp437"))
        glyph=mda.get(unicode_cp,[0]*14)+[0,0]
        rom[i*8:i*8+8]=glyph[:8]
        rom[2048+i*8:2048+i*8+8]=glyph[8:]
        if i<len(cga):rom[6144+i*8:6144+i*8+8]=[int(f"{x:08b}"[::-1],2) for x in cga[i]]
    return rom

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("cga",type=Path);p.add_argument("mda",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.write_text(json.dumps({"bytes":make_rom(a.cga.read_text(),a.mda.read_text())},separators=(",",":")))
