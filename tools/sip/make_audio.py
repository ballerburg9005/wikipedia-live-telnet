#!/usr/bin/env python3
"""Generate G.711-friendly 8 kHz mono SSTV test cards for a SIP lab."""
import argparse,sys,wave,io
from pathlib import Path
from array import array
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sstv_tx import MODES,encode_rgb,RATE
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__);p.add_argument("outdir",type=Path);p.add_argument("--image",type=Path);a=p.parse_args()
a.outdir.mkdir(parents=True,exist_ok=True)
for mode,(w,h,*_) in MODES.items():
    if a.image:
        from PIL import ImageOps
        with Image.open(a.image) as f: im=ImageOps.pad(f.convert("RGB"),(w,h),color="white")
    else:
        im=Image.new("RGB",(w,h),"#142519");d=ImageDraw.Draw(im)
        for i,col in enumerate(("white","yellow","cyan","green","magenta","red","blue","black")):
            d.rectangle((i*w//8,0,(i+1)*w//8,h//2),fill=col)
        d.text((5,h//2+6),"WIKI TELNET NIC / "+mode,fill="white")
        d.text((5,h//2+22),"GRAPHICS TEST",fill="#aaffaa")
    pcm=array("h");pcm.frombytes(encode_rgb(im.tobytes(),noise=.001,mode=mode)); 
    if sys.byteorder!="little":pcm.byteswap()
    # Voice band is 1200-2300 Hz; downsampling to 8 kHz preserves tones.
    result=array("h",pcm[::3])
    if sys.byteorder!="little":result.byteswap()
    with wave.open(str(a.outdir/(mode.lower()+".wav")),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(result.tobytes())
