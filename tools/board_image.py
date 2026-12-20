#!/usr/bin/env python3
"""Prepare a small JPEG paste for the board. No upload or network access."""
import argparse,base64,io,textwrap
from PIL import Image,ImageOps
p=argparse.ArgumentParser(description=__doc__);p.add_argument("image");a=p.parse_args()
with Image.open(a.image) as im:
    im=ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((160,120))
    buf=io.BytesIO()
    im.save(buf,format="JPEG",quality=40,optimize=True)
raw=buf.getvalue()
if len(raw)>12000:raise SystemExit("Image too large; resize first")
print("\n".join(textwrap.wrap(base64.b64encode(raw).decode(),64)))
print()
