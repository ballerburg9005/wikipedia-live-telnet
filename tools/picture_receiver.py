#!/usr/bin/env python3
"""Decode an opt-in RNET-JPEG telnet capture; optional Robot36 WAV output."""
import argparse
import base64
import hashlib
import binascii
import struct
import re
from pathlib import Path

BEGIN = b'BEGIN RNET-JPEG '
END = b'END RNET-JPEG'
MAX_JPEG = 48000  # maximum payload, including opt-in huge frames
MAX_FRAME = 96_000  # header, base64, CR/LF, plus narrow-screen wraps


def decode_frame_packet(frame):
    """Strict bounded decoder, accepting line-wrapped ASCII but not escapes."""
    if len(frame)>MAX_FRAME:
        raise ValueError('Frame is too large')
    match=re.match(rb'BEGIN RNET-(JPEG|WEBP|GIF|PCX|R24|R36|R72|M1|CGA) ',frame)
    if not match: raise ValueError('Missing frame markers')
    tag=match[1]; end=b'END RNET-'+tag
    if not frame.rstrip().endswith(end): raise ValueError('Missing frame end')
    payload=frame[match.end():].rstrip()[:-len(end)]
    parts=payload.split(None,1)
    if len(parts)!=2 or not parts[0].isdigit() or len(parts[0])>5:
        raise ValueError('Invalid frame length')
    size=int(parts[0])
    if not 4<=size<=MAX_JPEG:
        raise ValueError('Invalid frame size')
    compact=b''.join(parts[1].split())
    digest,encoded=compact[:64],compact[64:]
    if not re.fullmatch(rb'[a-f0-9]{64}',digest) or len(encoded)!=4*((size+2)//3):
        raise ValueError('Invalid frame header or payload length')
    data=base64.b64decode(encoded,validate=True)
    if len(data)!=size or hashlib.sha256(data).hexdigest().encode()!=digest:
        raise ValueError('Frame checksum mismatch')
    if tag==b'JPEG':
        valid=data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9')
    elif tag==b'WEBP':
        valid=valid_webp(data)
    elif tag in (b'GIF',b'R24',b'R36',b'R72'):
        valid=len(data)>=14 and data[:6] in (b'GIF87a',b'GIF89a') and 0<int.from_bytes(data[6:8],'little')<=320 and 0<int.from_bytes(data[8:10],'little')<=240 and data.endswith(b';')
    elif tag==b'CGA':
        try:decode_cga(data);valid=True
        except ValueError:valid=False
    elif tag==b'M1':
        try:decode_mono(data);valid=True
        except ValueError:valid=False
    else:
        valid=len(data)>=897 and data[0]==10 and data[2:4]==b'\x01\x08' and data[65]==1 and data[-769]==12 and 0<int.from_bytes(data[8:10],'little')-int.from_bytes(data[4:6],'little')+1<=320 and 0<int.from_bytes(data[10:12],'little')-int.from_bytes(data[6:8],'little')+1<=240
    if not valid: raise ValueError('Frame format mismatch')
    return {'JPEG':'jpeg','WEBP':'webp','GIF':'gif','PCX':'pcx','R24':'robot24','R36':'robot36','R72':'robot72','M1':'mono','CGA':'cga'}[tag.decode()],data

def valid_webp(data):
    # The station emits a single VP8 or VP8L image, no extra chunks or
    # animation. Check RIFF lengths and dimensions without a native decoder.
    if len(data)<25 or data[:4]!=b"RIFF" or data[8:12]!=b"WEBP":
        return False
    if int.from_bytes(data[4:8],"little")!=len(data)-8:
        return False
    size=int.from_bytes(data[16:20],"little")
    if len(data)!=20+size+(size&1):
        return False
    body=data[20:20+size]
    if data[12:16]==b"VP8L" and len(body)>=5 and body[0]==0x2f:
        bits=int.from_bytes(body[1:5],"little")
        if bits>>29: return False
        w,h=1+(bits&0x3fff),1+((bits>>14)&0x3fff)
    elif data[12:16]==b"VP8 " and len(body)>=10 and not body[0]&1 and body[3:6]==b"\x9d\x01\x2a":
        w=int.from_bytes(body[6:8],"little")&0x3fff
        h=int.from_bytes(body[8:10],"little")&0x3fff
    else:
        return False
    return 0<w<=640 and 0<h<=480

def decode_mono(data):
    if len(data)<8:raise ValueError("M1 header missing")
    magic,w,h,crc=struct.unpack(">2sHHH",data[:8])
    if magic!=b"M1" or (w,h) not in ((80,50),(160,100),(320,200)) or len(data)!=8+w*h//8:
        raise ValueError("M1 dimensions or length")
    bits=data[8:]
    if binascii.crc_hqx(bits,binascii.crc_hqx(data[:6],0xFFFF))!=crc:
        raise ValueError("M1 CRC mismatch")
    return w,h,bits

def mono_pbm(data):
    w,h,bits=decode_mono(data)
    return f"P4\n{w} {h}\n".encode()+bits

def decode_cga(data):
    if not 6<len(data)<=16006 or data[:2]!=b"C1":raise ValueError("C1 length or magic")
    scale,flag=data[2:4]
    if scale not in (1,2,4) or flag not in (0,1):raise ValueError("C1 geometry")
    n=16000//(scale*scale)
    raw=bytearray()
    if not flag:raw.extend(data[6:])
    else:
        pos=6
        while pos<len(data):
            ctl=data[pos];pos+=1;count=(ctl&127)+1
            if len(raw)+count>n:raise ValueError("C1 overflow")
            if ctl&128:
                if pos==len(data):raise ValueError("C1 truncated run")
                raw.extend(bytes([data[pos]])*count);pos+=1
            else:
                if pos+count>len(data):raise ValueError("C1 truncated literal")
                raw.extend(data[pos:pos+count]);pos+=count
    if len(raw)!=n or binascii.crc_hqx(raw,binascii.crc_hqx(data[:4],0xFFFF))!=int.from_bytes(data[4:6],"big"):
        raise ValueError("C1 size or CRC")
    return scale,bytes(raw)

def cga_png(data):
    from PIL import Image
    from io import BytesIO
    scale,raw=decode_cga(data)
    px=bytes((v>>shift)&3 for v in raw for shift in (6,4,2,0))
    im=Image.frombytes("P",(320//scale,200//scale),px)
    im.putpalette([0,0,0,85,255,255,255,85,255,255,255,255]+[0]*756)
    out=BytesIO();im.resize((320,200),Image.Resampling.NEAREST).save(out,format="PNG")
    return out.getvalue()

def decode_frame_bytes(frame):
    return decode_frame_packet(frame)[1]


def decode_frame(log):
    # Search from the end of the log for a complete, intact frame. Ignore
    # unrelated text, but do not attempt to repair corrupted image bytes.
    raw=log.encode('utf-8') if isinstance(log,str) else log
    for match in reversed(list(re.finditer(rb'END RNET-(JPEG|WEBP|GIF|PCX|R24|R36|R72|M1|CGA)',raw))):
        start=raw.rfind(b'BEGIN RNET-'+match[1]+b' ',max(0,match.start()-MAX_FRAME),match.start())
        if start>=0:
            try:return decode_frame_bytes(raw[start:match.end()])
            except ValueError:pass
    raise ValueError('No intact picture frame in capture')


def robot36_wav(jpeg,output):
    from io import BytesIO
    from PIL import Image, ImageOps
    from pysstv.color import Robot36
    with Image.open(BytesIO(jpeg),formats=['JPEG','GIF','PCX','WEBP']) as im:
        if im.width>640 or im.height>480:
            raise ValueError('Image exceeds RNET dimensions')
        frame=ImageOps.pad(im.convert('RGB'),(320,240),color='white')
        Robot36(frame,48000,16).write_wav(str(output))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('capture',type=Path);p.add_argument('output',type=Path);p.add_argument('--robot36',type=Path,help='Also write an SSTV WAV file (requires Pillow and pysstv)');a=p.parse_args()
    jpeg=decode_frame(a.capture.read_bytes())
    if jpeg.startswith(b'M1'):
        if a.robot36:raise SystemExit('M1 capture is a packed bitmap; export to PBM first.')
        a.output.write_bytes(mono_pbm(jpeg))
    else:a.output.write_bytes(jpeg)
    print('Saved',a.output)
    if a.robot36:
        robot36_wav(jpeg,a.robot36)
        print('Saved Robot36 audio:',a.robot36)

if __name__=='__main__':main()
