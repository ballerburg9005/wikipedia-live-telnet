#!/usr/bin/env python3
"""Decode an opt-in RNET-JPEG telnet capture; optional Robot36 WAV output."""
import argparse
import base64
import hashlib
import re
from pathlib import Path


def decode_frame(log):
    # Ignore CR/LF and terminal wrapping inside a captured frame. A correct
    # digest is required, so terminal escape or dropped bytes never pass.
    matches=list(re.finditer(r'BEGIN RNET-JPEG\s+(\d+)\s+([0-9a-f\s]+?)\s+([A-Za-z0-9+/=\s]+?)END RNET-JPEG',log,re.S))
    for m in reversed(matches):
        if int(m[1])>12000: continue
        # SHA is exactly 64 hex digits; regex greediness can be ambiguous
        # for a wrapped header, so remove whitespace then split at 64.
        combined=re.sub(r'\s+','',m[2]+m[3]);digest=combined[:64];encoded=combined[64:]
        try: data=base64.b64decode(encoded,validate=True)
        except ValueError: continue
        if len(data)==int(m[1]) and hashlib.sha256(data).hexdigest()==digest and data.startswith(b'\xff\xd8'):
            return data
    raise ValueError('No intact RNET-JPEG frame in capture')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('capture',type=Path);p.add_argument('output',type=Path);p.add_argument('--robot36',type=Path,help='Also write an SSTV WAV file (requires Pillow and pysstv)');a=p.parse_args()
    a.output.write_bytes(decode_frame(a.capture.read_text(errors='replace')))
    print('Saved',a.output)
    if a.robot36:
        from PIL import Image, ImageOps
        from pysstv.color import Robot36
        with Image.open(a.output) as im:
            frame=ImageOps.pad(im.convert('RGB'),(320,240),color='black')
            Robot36(frame,48000,16).write_wav(str(a.robot36))
        print('Saved Robot36 audio:',a.robot36)

if __name__=='__main__':main()
