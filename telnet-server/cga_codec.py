"""NIC C1: compact 4-colour, packed raster for an original CGA adapter."""
import binascii
import io
import struct
from PIL import Image, ImageOps

SCALES={"tiny":2,"full":1,"huge":1,"frame":1}
# Actual CGA RGBI palette 1, high intensity (black, cyan, magenta, white).
PALETTE=(0,0,0, 85,255,255, 255,85,255, 255,255,255)
def packbits(raw):
    """High bit means repeat the following byte; low seven bits count-1.
    Otherwise count-1 followed by literal bytes. Runs of >=3 are worthwhile."""
    out=bytearray(); i=0
    while i<len(raw):
        n=1
        while n<128 and i+n<len(raw) and raw[i+n]==raw[i]:n+=1
        if n>=3:
            out.extend((0x80|n-1,raw[i]));i+=n;continue
        start=i
        i+=n
        while i<len(raw) and i-start<128:
            if raw[i:i+3]==bytes([raw[i]])*3:break
            i+=1
        out.append(i-start-1);out.extend(raw[start:i])
    return bytes(out)

def cga_payload(raster,size="full"):
    scale=SCALES[size];w,h=320//scale,200//scale
    with Image.open(io.BytesIO(raster),formats=["JPEG","GIF","PCX","PNG","WEBP"]) as im:
        if im.width>640 or im.height>480:raise ValueError("CGA source too large")
        # A 320x200 CRT fills a 4:3 physical screen; correct pixel aspect
        # while letterboxing a 4:3 source rather than stretching it twice.
        im=im.convert("RGB")
        palette={tuple(PALETTE[i:i+3]) for i in range(0,len(PALETTE),3)}
        colors=im.getcolors(5)
        native=im.size==(w,h) and colors is not None and all(c in palette for _,c in colors)
        if not native:
            im=ImageOps.pad(im,(w,h*6//5),method=Image.Resampling.LANCZOS,color=(0,0,0))
            im=im.resize((w,h),Image.Resampling.LANCZOS)
        p=Image.new("P",(1,1));p.putpalette(list(PALETTE)+[0,0,0]*252)
        pixels=im.quantize(palette=p,dither=Image.Dither.NONE if native else Image.Dither.FLOYDSTEINBERG).tobytes()
        # Unused palette entries are black, not distinct colors.
        pix=bytes(x if x<4 else 0 for x in pixels)
    raw=bytes((a<<6)|(b<<4)|(c<<2)|d for a,b,c,d in zip(pix[::4],pix[1::4],pix[2::4],pix[3::4]))
    packed=packbits(raw)
    flag=int(len(packed)<len(raw));body=packed if flag else raw
    header=b"C1"+bytes((scale,flag))
    crc=binascii.crc_hqx(raw,binascii.crc_hqx(header,0xFFFF))
    return header+struct.pack(">H",crc)+body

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
