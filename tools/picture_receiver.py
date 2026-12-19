#!/usr/bin/env python3
"""Decode an opt-in RNET-JPEG telnet capture; optional Robot36 WAV output."""
import argparse
import base64
import hashlib
import re
from pathlib import Path

BEGIN = b'BEGIN RNET-JPEG '
END = b'END RNET-JPEG'
MAX_JPEG = 12000
MAX_FRAME = 24_000  # header, base64, CR/LF, plus narrow-screen wraps


def decode_frame_bytes(frame):
    """Strict bounded decoder, accepting line-wrapped ASCII but not escapes."""
    if len(frame)>MAX_FRAME:
        raise ValueError('Frame is too large')
    if not frame.startswith(BEGIN) or not frame.rstrip().endswith(END):
        raise ValueError('Missing frame markers')
    payload=frame[len(BEGIN):].rstrip()[:-len(END)]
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
    if len(data)!=size or hashlib.sha256(data).hexdigest().encode()!=digest or not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Frame checksum or JPEG format mismatch')
    return data


def decode_frame(log):
    # Search from the end of the log for a complete, intact frame. Ignore
    # unrelated text, but do not attempt to repair corrupted image bytes.
    raw=log.encode('utf-8') if isinstance(log,str) else log
    previous=len(raw)
    while (end:=raw.rfind(END,0,previous))>=0:
        start=raw.rfind(BEGIN,max(0,end-MAX_FRAME),end)
        if start>=0:
            try:return decode_frame_bytes(raw[start:end+len(END)])
            except ValueError:pass
        previous=end
    raise ValueError('No intact RNET-JPEG frame in capture')


def robot36_wav(jpeg,output):
    from io import BytesIO
    from PIL import Image, ImageOps
    from pysstv.color import Robot36
    with Image.open(BytesIO(jpeg),formats=['JPEG']) as im:
        if im.width>160 or im.height>120:
            raise ValueError('Image exceeds RNET dimensions')
        frame=ImageOps.pad(im.convert('RGB'),(320,240),color='black')
        Robot36(frame,48000,16).write_wav(str(output))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('capture',type=Path);p.add_argument('output',type=Path);p.add_argument('--robot36',type=Path,help='Also write an SSTV WAV file (requires Pillow and pysstv)');a=p.parse_args()
    jpeg=decode_frame(a.capture.read_bytes())
    a.output.write_bytes(jpeg)
    print('Saved',a.output)
    if a.robot36:
        robot36_wav(jpeg,a.robot36)
        print('Saved Robot36 audio:',a.robot36)

if __name__=='__main__':main()
