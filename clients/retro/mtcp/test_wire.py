#!/usr/bin/env python3
"""Exercise the same C++ parser/scaler against the actual C1 protocol."""
import base64
import binascii
import hashlib
from pathlib import Path
import random
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent

def frame(scale, compressed, corrupt=False):
    width,height=80//scale,200//scale
    if compressed:
        raw=b"".join(bytes([0x1b if y%2==0 else 0xe4])*width for y in range(height))
        body=b"".join(bytes([0x80|width-1,raw[y*width]]) for y in range(height))
    else:
        rng=random.Random(scale)
        raw=bytes(rng.randrange(256) for _ in range(width*height))
        body=raw
    head=b"C1"+bytes([scale,int(compressed)])
    crc=binascii.crc_hqx(raw,binascii.crc_hqx(head,0xffff))
    payload=head+(crc^int(corrupt)).to_bytes(2,"big")+body
    b64=base64.b64encode(payload)
    wire=b"BEGIN RNET-CGA "+str(len(payload)).encode()+b" "+hashlib.sha256(payload).hexdigest().encode()+b"\r\n"
    wire+=b"\r\n".join(b64[i:i+57] for i in range(0,len(b64),57))+b"\r\nEND RNET-CGA"
    expected=bytearray(16384)
    for y in range(200):
        row=raw[(y//scale)*width:(y//scale+1)*width]
        pixels=[(v>>s)&3 for v in row for s in (6,4,2,0)]
        pixels=[v for v in pixels for _ in range(scale)]
        addr=(y%2)*8192+(y//2)*80
        expected[addr:addr+80]=bytes((a<<6)|(b<<4)|(c<<2)|d for a,b,c,d in zip(pixels[::4],pixels[1::4],pixels[2::4],pixels[3::4]))
    return wire,expected

def main():
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/"test"
        subprocess.run(["g++","-std=c++98","-Wall","-Wextra","-Werror","-O2",str(HERE/"nicwire.cpp"),str(HERE/"wire_harness.cpp"),"-o",str(target)],check=True)
        for size in (1,7,37,257):
            fixtures=[frame(s,c) for s in (1,2,4) for c in (False,True)]
            corrupt=frame(2,True,True)[0]
            cut=frame(4,False)[0][:99]+b"\x1b[2J"
            prefix=b"BEGIN unrelated\r\nB"
            batch=prefix+b"".join(f[0]+b"\r\narticle\r\n" for f in fixtures)+corrupt+cut+b"last B"
            result=subprocess.run([str(target),str(size)],input=batch,cwd=tmp,capture_output=True,check=True)
            assert result.stdout==prefix+b"\r\narticle\r\n"*6+b"\x1b[2Jlast B",result.stdout
            assert result.stderr.count(b"status 1")==8,result.stderr
            assert result.stderr.count(b"status 2")==2,result.stderr
            assert result.stderr.count(b"picture ")==6,result.stderr
            for i,(_,expected) in enumerate(fixtures,1):
                assert (Path(tmp)/f"picture-{i}.bin").read_bytes()==expected
    print("PASS C1 framing, 6 CGA geometries/compressions, exact 2-bank VRAM, split prefixes, CRC and truncated-frame recovery")
if __name__=="__main__":main()
