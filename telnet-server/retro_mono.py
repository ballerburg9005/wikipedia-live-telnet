"""NIC M1 raster: 1-bit PBM-order pixels plus dimensions and CRC-16."""
import binascii
import io
import struct
from PIL import Image, ImageOps

SIZES={"tiny":(80,50),"frame":(160,100),"full":(160,100),"huge":(320,200)}

def mono_payload(raster,size="full"):
    """Transform a gateway-generated, already bounded raster, not a raw upload."""
    w,h=SIZES[size]
    with Image.open(io.BytesIO(raster),formats=["JPEG","GIF","PCX","PNG"]) as im:
        if im.width>320 or im.height>240:raise ValueError("Raster outside picture bounds")
        gray=ImageOps.pad(im.convert("L"),(w,h),method=Image.Resampling.LANCZOS,color=255)
        # File convention: one bit means black; white padding remains zero.
        pixels=ImageOps.invert(gray).convert("1",dither=Image.Dither.FLOYDSTEINBERG).tobytes()
    header=struct.pack(">2sHH",b"M1",w,h)
    crc=binascii.crc_hqx(header,0xFFFF)
    crc=binascii.crc_hqx(pixels,crc)
    return header+struct.pack(">H",crc)+pixels
