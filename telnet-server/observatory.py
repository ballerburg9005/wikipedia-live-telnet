"""Small-scale, on-demand weather graphics from documented public sources.

No browser scraping, API credentials or opaque weather estimates. RainViewer
tiles are observations; Open-Meteo wind graphics are model forecasts.
"""
import asyncio
import gzip
import io
import json
import math
import re
import time
from collections import OrderedDict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import aiohttp
from retrieval import fetch, web_session
from weather_station import hourly_values, valid_number, direction, windy_url

RADAR_INDEX="https://api.rainviewer.com/public/weather-maps.json"
RADAR_HOST="https://tilecache.rainviewer.com"
RADAR_ZOOMS=(5,6,7)
SOLAR_IMAGES=[
    ("GOES SUVI 131 A / hot flare plasma","https://services.swpc.noaa.gov/images/animations/suvi/primary/131/latest.png"),
    ("SDO AIA 193 A / corona","https://sdo.gsfc.nasa.gov/assets/img/latest/latest_512_0193.jpg"),
    ("SDO AIA 131 A / hot flare plasma","https://sdo.gsfc.nasa.gov/assets/img/latest/latest_512_0131.jpg"),
    ("SDO AIA 304 A / chromosphere","https://sdo.gsfc.nasa.gov/assets/img/latest/latest_512_0304.jpg"),
    ("SDO HMI / visible solar disk","https://sdo.gsfc.nasa.gov/assets/img/latest/latest_512_HMIIC.jpg"),
]
# Global bounded cache: small number of users, fetch only on request.
_tiles=OrderedDict()
_tile_lock=asyncio.Lock()
_index=None
_index_lock=asyncio.Lock()
# Provider limits 100 requests per IP/min; reserve room for metadata and other
# legitimate requests. Never send more than 80 tile requests in any 60s window.
_requests=[]
_slots=asyncio.Semaphore(4)

def parse_radar_index(raw):
    doc=json.loads(raw)
    if doc.get("host")!=RADAR_HOST:raise ValueError("Unexpected radar host")
    result=[]
    for row in doc.get("radar",{}).get("past",[])[:32]:
        stamp,path=row.get("time"),row.get("path")
        if type(stamp)==int and 0<stamp<4102444800 and isinstance(path,str) and re.fullmatch(r"/v2/radar/[A-Za-z0-9_-]{1,64}",path):
            result.append((stamp,path))
    return sorted(set(result),reverse=True)[:12]

async def radar_index():
    global _index
    async with _index_lock:
        if _index and time.monotonic()-_index[0]<90:return _index[1]
        try:
            async with web_session() as session:raw,_=await fetch(session,RADAR_INDEX)
            frames=parse_radar_index(raw)
            _index=(time.monotonic(),frames)
            return frames
        except (ValueError,TypeError,AttributeError,aiohttp.ClientError,asyncio.TimeoutError):
            return []

def project(lat,lon,z):
    world=256*(1<<z)
    lat=max(-85.05112878,min(85.05112878,lat))
    return (lon+180)/360*world,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)*world/2

def map_geometry(place,zoom):
    cx,cy=project(place.latitude,place.longitude,zoom)
    return math.floor(cx-160), math.floor(cy-94), 320,188

async def tile(session,path,z,x,y):
    if not 0<=y<(1<<z):return None
    x=x%(1<<z)
    coverage=path=="/v2/coverage/0"
    key=(path,z,x,y)
    async with _tile_lock:
        cached=_tiles.get(key)
        if cached and time.monotonic()-cached[0]<(3600 if coverage else 600):
            _tiles.move_to_end(key);return cached[1]
        _requests[:]=[t for t in _requests if time.monotonic()-t<60]
        if len(_requests)>=80:return None
        _requests.append(time.monotonic())
    url=f"{RADAR_HOST}{path}/256/{z}/{x}/{y}/"+("0/0_0.png" if coverage else "2/0_1.png")
    try:
        async with _slots:
            async with session.get(url,allow_redirects=False) as response:
                if response.status!=200 or response.content_type!="image/png":return None
                raw=bytearray()
                async for part in response.content.iter_chunked(16384):
                    raw.extend(part)
                    if len(raw)>256*1024:return None
        # The provider is fixed; still bound dimensions before decoding.
        with Image.open(io.BytesIO(raw),formats=["PNG"]) as im:
            if im.size!=(256,256):return None
            im.verify()
        data=bytes(raw)
    except (OSError,ValueError,aiohttp.ClientError,asyncio.TimeoutError,Image.DecompressionBombError):return None
    async with _tile_lock:
        _tiles[key]=(time.monotonic(),data);_tiles.move_to_end(key)
        while len(_tiles)>96 or sum(len(v[1]) for v in _tiles.values())>6*1024*1024:_tiles.popitem(last=False)
    return data

@lru_cache(maxsize=1)
def geography():
    with gzip.open(Path(__file__).with_name("natural_earth_lines.json.gz"),"rt") as fp:
        return json.load(fp)

def fonts():
    return ImageFont.load_default(size=10),ImageFont.load_default(size=12)

def png_bytes(image):
    out=io.BytesIO();image.save(out,format="PNG",optimize=True);return out.getvalue()

def decode_tile(data):
    if not data:return None
    with Image.open(io.BytesIO(data),formats=["PNG"]) as im:
        if im.size!=(256,256):return None
        return im.convert("RGBA")

def draw_geography(canvas,left,top,z):
    draw=ImageDraw.Draw(canvas)
    world=256*(1<<z)
    for series,color in zip(geography(),("#9faea3","#5c7669")):
        for line in series:
            coords=[]
            for ilon,ilat in line:
                x,y=project(ilat/100,ilon/100,z)
                x=((x-left+world/2)%world)-world/2
                coords.append((x,y-top))
            for a,b in zip(coords,coords[1:]):
                if abs(a[0]-b[0])>world/2:continue
                if max(a[0],b[0])<0 or min(a[0],b[0])>320 or max(a[1],b[1])<0 or min(a[1],b[1])>188:continue
                draw.line((a,b),fill=color,width=1)

def compose_radar(place,z,frame,tiles):
    left,top,w,h=map_geometry(place,z)
    base=Image.new("RGBA",(w,h),"#142b34")
    echo=Image.new("RGBA",(w,h))
    mask=Image.new("RGBA",(w,h))
    missing=0;coverage_missing=0;good=0
    for (x,y),radar,coverage in tiles:
        dx,dy=x*256-left,y*256-top
        r=decode_tile(radar);c=decode_tile(coverage)
        if r is not None:echo.paste(r,(dx,dy));good+=1
        else:
            missing+=1
            ImageDraw.Draw(mask).rectangle((dx,dy,dx+255,dy+255),fill=(160,160,160,185))
        if c is not None:
            # Black / opaque means no radar coverage; gray tint distinguishes
            # from an area without detected precipitation.
            alpha=c.getchannel("A")
            shade=Image.new("RGBA",(256,256),(115,110,110,0));shade.putalpha(alpha.point(lambda v:v*2//3))
            if r is not None:mask.paste(shade,(dx,dy))
        else:
            coverage_missing+=1
            if r is not None:ImageDraw.Draw(mask).rectangle((dx,dy,dx+255,dy+255),fill=(110,95,85,110))
    if not good:return None
    base.alpha_composite(mask)
    draw_geography(base,left,top,z)
    base.alpha_composite(echo)
    d=ImageDraw.Draw(base);font,title=fonts()
    d.line((160-7,94,160+7,94),fill="white",width=1)
    d.line((160,94-7,160,94+7),fill="white",width=1)
    d.ellipse((157,91,163,97),outline="#ffd264",width=1)
    km_per_px=40075*math.cos(math.radians(place.latitude))/(256*(1<<z))
    scale=min((10,20,50,100,200,500),key=lambda k:abs(k-70*km_per_px))
    n=int(scale/max(km_per_px,.001))
    if 10<=n<=145:
        d.rectangle((5,h-25,12+n,h-3),fill="#17252a")
        d.line((8,h-8,8+n,h-8),fill="white",width=2)
        d.text((8,h-23),str(scale)+" km",font=font,fill="white")
    d.text((w-16,3),"N",font=font,fill="white")
    d.polygon([(w-13,15),(w-17,23),(w-9,23)],fill="white")
    img=Image.new("RGB",(320,240),"#111b20");img.paste(base.convert("RGB"),(0,30))
    d=ImageDraw.Draw(img);stamp=datetime.fromtimestamp(frame[0],timezone.utc)
    d.text((4,1),place.label[:45],font=title,fill="#eaf3f3")
    d.text((4,16),f"RADAR {stamp:%d.%m %H:%M} UTC / Z{z}",font=font,fill="#c9e6ef")
    d.text((4,220),"RainViewer / Natural Earth",font=font,fill="white")
    d.text((4,230),"Blue/colored: echo | Gray: unavailable",font=font,fill="#c1cccc")
    # Pixel coverage is not a forecast or local precipitation probability.
    return png_bytes(img),missing,coverage_missing

async def radar_map(place,z=6,frame=None):
    if z not in RADAR_ZOOMS or abs(place.latitude)>85:return None
    if frame is None:
        frames=await radar_index()
        if not frames:return None
        frame=frames[0]
    left,top,w,h=map_geometry(place,z)
    coords=[(x,y) for x in range(left//256,(left+w-1)//256+1) for y in range(top//256,(top+h-1)//256+1)]
    try:
        async with web_session() as session:
            values=await asyncio.gather(*(tile(session,p,z,x,y) for x,y in coords for p in (frame[1],"/v2/coverage/0")))
        tiles=[(pos,values[2*i],values[2*i+1]) for i,pos in enumerate(coords)]
        return await asyncio.to_thread(compose_radar,place,z,frame,tiles)
    except (ValueError,OSError,TypeError,Image.DecompressionBombError,aiohttp.ClientError,asyncio.TimeoutError):return None

def wind_picture(place,doc):
    rows=hourly_values(doc)
    if not rows or not any(valid_number(r[1]) or valid_number(r[2]) for r in rows):return None
    image=Image.new("RGB",(320,240),"#122021")
    d=ImageDraw.Draw(image);font,title=fonts()
    d.text((5,2),place.label[:43],font=title,fill="white")
    d.text((5,17),"24H WIND / GUST (km/h) - MODEL",font=font,fill="#c6e7ea")
    x0,x1,y0,y1=32,312,34,145
    peak=max((v for row in rows for v in row[1:3] if valid_number(v)),default=1)
    maximum=max(10,math.ceil(peak/10)*10)
    def x(i):return x0+(x1-x0)*i/max(1,len(rows)-1)
    def y(v):return y1-(y1-y0)*max(0,min(maximum,v))/maximum
    for k in range(5):
        val=maximum*(4-k)/4;py=y(val)
        d.line((x0,py,x1,py),fill="#38514f")
        d.text((2,int(py)-5),f"{val:.0f}",font=font,fill="#d3dddb")
    for idx,color in ((1,"#63e6d3"),(2,"#fbd17b")):
        prev=None
        for i,row in enumerate(rows):
            val=row[idx]
            if not valid_number(val):prev=None;continue
            point=(x(i),y(val))
            if prev is not None:d.line((prev,point),fill=color,width=2)
            else:d.ellipse((point[0]-1,point[1]-1,point[0]+1,point[1]+1),fill=color)
            prev=point
    d.text((36,147),"Speed",font=font,fill="#63e6d3");d.text((105,147),"Gust",font=font,fill="#fbd17b")
    rainmax=max(1,max((r[4] for r in rows if valid_number(r[4])),default=0))
    d.text((2,163),"rain",font=font,fill="#74bfff")
    d.text((2,174),f"{rainmax:g}mm",font=font,fill="#c3d9d9")
    d.line((x0,199,x1,199),fill="#38514f")
    for i,row in enumerate(rows):
        if valid_number(row[4]):
            d.rectangle((x(i)-3,199-33*max(0,row[4])/rainmax,x(i)+3,199),fill="#74bfff")
        if i%6==0 or i==len(rows)-1:
            stamp=row[0][11:16];xx=min(x(i)-10,285)
            d.text((xx,200),stamp,font=font,fill="#c3d9d9")
            d.text((xx,212),direction(row[3]),font=font,fill="#c3d9d9")
    d.text((4,227),"Open-Meteo / local time / wind from",font=font,fill="#e3eeee")
    return png_bytes(image)

# Coarse on-demand wind field, model samples rather than interpolated claims.
_wind_cache=OrderedDict()
_wind_lock=asyncio.Lock()

def unproject(x,y,z):
    world=256*(1<<z)
    return math.degrees(math.atan(math.sinh(math.pi*(1-2*y/world)))),((x/world*360)%360)-180

def wind_grid(place,z=6):
    left,top,w,h=map_geometry(place,z)
    return [(x,y,*unproject(left+x,top+y,z)) for y in (30,94,158) for x in (32,96,160,224,288)]

def render_wind_field(place,z,grid,rows):
    if not isinstance(rows,list) or len(rows)!=len(grid):return None
    left,top,w,h=map_geometry(place,z)
    base=Image.new("RGB",(w,h),"#142b34");draw_geography(base,left,top,z)
    d=ImageDraw.Draw(base);font,title=fonts();seen=0;stamps=[]
    for (x,y,_,_),row in zip(grid,rows):
        if not isinstance(row,dict):continue
        current=row.get("current",{})
        speed,bearing=current.get("wind_speed_10m"),current.get("wind_direction_10m")
        if not valid_number(speed) or not valid_number(bearing):
            d.text((x-5,y),"?",font=font,fill="#848f94");continue
        stamp=current.get("time")
        if isinstance(stamp,str):stamps.append(stamp)
        seen+=1
        color="#9be5da" if speed<20 else "#f2db78" if speed<40 else "#ef915a"
        # Direction is meteorological FROM. The arrow shows motion TO.
        angle=math.radians(bearing+180);dx=math.sin(angle);dy=-math.cos(angle)
        length=min(19,5+speed*.28)
        a=(x-dx*length*.7,y-dy*length*.7);b=(x+dx*length,y+dy*length)
        if speed<1:
            d.ellipse((x-3,y-3,x+3,y+3),outline=color)
        else:
            d.line((a,b),fill=color,width=2)
            d.polygon([b,(b[0]-dx*7-dy*4,b[1]-dy*7+dx*4),(b[0]-dx*7+dy*4,b[1]-dy*7-dx*4)],fill=color)
        label=f"{speed:.0f}"
        d.rectangle((x-9,y+13,x+11,y+25),fill="#17252a")
        d.text((x-8,y+13),label,font=font,fill="white")
    if not seen:return None
    d.rectangle((156,90,164,98),outline="white")
    img=Image.new("RGB",(320,240),"#111b20");img.paste(base,(0,30))
    d=ImageDraw.Draw(img);stamp=min(stamps) if stamps else ""
    d.text((4,1),place.label[:45],font=title,fill="white")
    d.text((4,16),"MODEL WIND 10m / "+stamp[5:16].replace("T"," ")+" UTC",font=font,fill="#c9e6ef")
    d.text((4,220),"Arrows: flow toward / speed km/h",font=font,fill="white")
    d.text((4,230),"Open-Meteo / Natural Earth",font=font,fill="#c1cccc")
    return png_bytes(img),stamp,seen

async def wind_field(place,z=6):
    from weather_station import FORECAST
    if abs(place.latitude)>85:return None
    key=(round(place.latitude,2),round(place.longitude,2),z)
    async with _wind_lock:
        hit=_wind_cache.get(key)
        if hit and time.monotonic()-hit[0]<600:return hit[1]
        grid=wind_grid(place,z)
        try:
            async with web_session() as session:
                raw,_=await fetch(session,FORECAST,{"latitude":",".join(f"{r[2]:.4f}" for r in grid),"longitude":",".join(f"{r[3]:.4f}" for r in grid),
                    "current":"wind_speed_10m,wind_direction_10m","timezone":"UTC","forecast_days":1})
            result=await asyncio.to_thread(render_wind_field,place,z,grid,json.loads(raw))
            if result:
                _wind_cache[key]=(time.monotonic(),result);_wind_cache.move_to_end(key)
                while len(_wind_cache)>12:_wind_cache.popitem(last=False)
            return result
        except (ValueError,TypeError,AttributeError,OSError,aiohttp.ClientError,asyncio.TimeoutError):return None
