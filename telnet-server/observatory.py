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
from datetime import datetime, timezone, timedelta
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

def draw_geography(canvas,left,top,z,scale=1):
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
                draw.line(tuple((x*scale,y*scale) for x,y in (a,b)),fill=color,width=scale)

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

# Hourly forecast maps are deliberately separate from radar observations.
# A small regular Mercator grid limits provider traffic and avoids claims
# of street-level precision. Each forecast batch supplies the whole timeline.
MODEL_COLS, MODEL_ROWS = 9, 5
MODEL_FIELDS = ("precipitation","cloud_cover","wind_speed_10m","wind_direction_10m")
MODEL_HOURS = 24
_model_cache=OrderedDict()
_model_lock=asyncio.Lock()
_model_requests=[]

def forecast_grid(place,z):
    left,top,w,h=map_geometry(place,z)
    return [(x,y,*unproject(left+x,top+y,z))
            for y in ((r+.5)*h/MODEL_ROWS for r in range(MODEL_ROWS))
            for x in ((c+.5)*w/MODEL_COLS for c in range(MODEL_COLS))]

def parse_forecast_grid(rows,grid,now=None):
    """Align each location by valid UTC hour; never invent missing observations."""
    if not isinstance(rows,list) or len(rows)!=len(grid):return []
    now=now or datetime.now(timezone.utc)
    first=now.replace(minute=0,second=0,microsecond=0)
    if first<now:first=first+timedelta(hours=1)
    first_stamp=first.strftime("%Y-%m-%dT%H:%M")
    locations=[];times=set()
    for row in rows:
        lookup={}
        hourly=row.get("hourly",{}) if isinstance(row,dict) else {}
        if isinstance(hourly,dict):
            stamps=hourly.get("time",[])
            if isinstance(stamps,list):
                for i,stamp in enumerate(stamps[:72]):
                    if not isinstance(stamp,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d",stamp) or stamp<first_stamp:continue
                    try:
                        dt=datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
                    except ValueError:continue
                    if not 0<=(dt-first).total_seconds()<MODEL_HOURS*3600:continue
                    values=[]
                    for key in MODEL_FIELDS:
                        a=hourly.get(key)
                        value=a[i] if isinstance(a,list) and i<len(a) else None
                        if not valid_number(value) or not 0<=value<=(100 if key=="cloud_cover" else 360 if key=="wind_direction_10m" else 500):value=None
                        values.append(value)
                    lookup[stamp]=tuple(values);times.add(stamp)
        locations.append(lookup)
    result=[]
    for stamp in sorted(times):
        values=[loc.get(stamp,(None,)*4) for loc in locations]
        if any(any(v is not None for v in sample) for sample in values):
            result.append((stamp,values))
    return result

async def forecast_grid_frames(place,z=6):
    from weather_station import FORECAST
    if z not in RADAR_ZOOMS or abs(place.latitude)>85:return []
    key=(round(place.latitude,3),round(place.longitude,3),z)
    async with _model_lock:
        hit=_model_cache.get(key)
        if hit and time.monotonic()-hit[0]<600:
            _model_cache.move_to_end(key);return hit[1]
        now=time.monotonic()
        _model_requests[:]=[t for t in _model_requests if now-t<86400]
        # Forty-five coordinates per batch. Bound the total provider load,
        # including errors and concurrent sessions requesting new areas.
        if len(_model_requests)>=100 or sum(now-t<300 for t in _model_requests)>=6:return []
        _model_requests.append(now)
        grid=forecast_grid(place,z)
        try:
            async with web_session() as session:
                raw,_=await fetch(session,FORECAST,{"latitude":",".join(f"{r[2]:.4f}" for r in grid),
                    "longitude":",".join(f"{r[3]:.4f}" for r in grid),"hourly":",".join(MODEL_FIELDS),
                    "timezone":"UTC","forecast_days":2,"cell_selection":"nearest"})
            result=parse_forecast_grid(json.loads(raw),grid)
        except (ValueError,TypeError,AttributeError,OSError,aiohttp.ClientError,asyncio.TimeoutError):
            result=[]
        if result:
            _model_cache[key]=(time.monotonic(),result);_model_cache.move_to_end(key)
            while len(_model_cache)>10:_model_cache.popitem(last=False)
        return result

def _model_surface(values,field,width,height):
    f=Image.new("F",(MODEL_COLS,MODEL_ROWS));mask=Image.new("F",f.size)
    f.putdata([v[field] if v[field] is not None else 0 for v in values])
    mask.putdata([1 if v[field] is not None else 0 for v in values])
    return f.resize((width,height),Image.Resampling.BILINEAR),mask.resize((width,height),Image.Resampling.BILINEAR)

def _wind_arrow(d,x,y,speed,bearing,scale=1):
    color="#f0f9e3" if speed<25 else "#ffe284" if speed<45 else "#ffb174"
    if speed<1:
        d.ellipse((x-3*scale,y-3*scale,x+3*scale,y+3*scale),outline="#101921",width=3*scale)
        d.ellipse((x-3*scale,y-3*scale,x+3*scale,y+3*scale),outline=color,width=scale)
        return
    angle=math.radians(bearing+180) # meteorological FROM -> flow TO
    dx=math.sin(angle);dy=-math.cos(angle)
    length=min(17,7+speed*.22)*scale
    a=(x-dx*length*.7,y-dy*length*.7);b=(x+dx*length,y+dy*length)
    tip=[b,(b[0]-(dx*6+dy*4)*scale,b[1]-(dy*6-dx*4)*scale),(b[0]-(dx*6-dy*4)*scale,b[1]-(dy*6+dx*4)*scale)]
    d.line((a,b),fill="#0b141a",width=4*scale);d.line((a,b),fill=color,width=2*scale)
    d.polygon(tip,fill=color,outline="#142129")

# Fixed scale across every frame: never rescale the rain colors with time.
RAIN_COLORS=((.5,(36,166,209)),(2,(37,193,142)),(5,(240,196,80)),(float("inf"),(242,111,63)))

def rain_color(value):
    # <0.1 mm is shown as cloud/clear rather than an exaggerated echo.
    if value<.1:return None
    return next(color for bound,color in RAIN_COLORS if value<bound)

def compose_forecast(place,z,frame,arrows=True,scale=1):
    if scale not in (1,2):raise ValueError("Invalid map resolution")
    stamp,values=frame;grid=forecast_grid(place,z)
    if len(values)!=len(grid):return None
    left,top,w,h=map_geometry(place,z);w*=scale;h*=scale
    rain,rm=_model_surface(values,0,w,h);cloud,cm=_model_surface(values,1,w,h)
    rp,cp,rmp,cmp=rain.load(),cloud.load(),rm.load(),cm.load()
    base=Image.new("RGB",(w,h));pixels=base.load();seen=sum(v[0] is not None and v[1] is not None for v in values)
    for y in range(h):
        for x in range(w):
            if rmp[x,y]<.999 or cmp[x,y]<.999:
                pixels[x,y]=(84,82,84) if (x+y)%(8*scale)<2*scale else (54,55,59)
                continue
            c=min(1,max(0,cp[x,y]/100))
            shade=tuple(round(a+(b-a)*c) for a,b in zip((19,43,52),(160,169,173)))
            col=rain_color(rp[x,y])
            pixels[x,y]=tuple(round(.15*a+.85*b) for a,b in zip(shade,col)) if col else shade
    draw_geography(base,left,top,z,scale)
    d=ImageDraw.Draw(base);font=ImageFont.load_default(size=10*scale);title=ImageFont.load_default(size=12*scale)
    wind_count=0
    if arrows:
        for i,((x,y,_,_),v) in enumerate(zip(grid,values)):
            if (i%MODEL_COLS)%2 or i//MODEL_COLS%2:continue
            if v[2] is None or v[3] is None:continue
            _wind_arrow(d,x*scale,y*scale,v[2],v[3],scale);wind_count+=1
            label=f"{v[2]:.0f}"
            d.text(((x-5)*scale,(y-19 if i//MODEL_COLS==MODEL_ROWS-1 else y+11)*scale),label,font=font,fill="white",stroke_width=scale,stroke_fill="#233039")
    def coords(*v):return tuple(n*scale for n in v)
    d.line(coords(153,94,167,94),fill="white",width=scale)
    d.line(coords(160,87,160,101),fill="white",width=scale)
    d.ellipse(coords(157,91,163,97),outline="#ffd264",width=scale)
    km_per_px=40075*math.cos(math.radians(place.latitude))/(256*(1<<z))
    distance=min((10,20,50,100,200,500),key=lambda k:abs(k-70*km_per_px));n=int(distance/max(km_per_px,.001))
    if 10<=n<=145:
        d.rectangle(coords(4,182,12+n,187),fill="#17252a")
        d.line(coords(8,184,8+n,184),fill="white",width=scale)
        d.text(coords(12+n,176),f"{distance} km",font=font,fill="white",stroke_width=scale,stroke_fill="#17252a")
    img=Image.new("RGB",(320*scale,240*scale),"#111b20");img.paste(base,(0,29*scale))
    d=ImageDraw.Draw(img)
    try:date=datetime.fromisoformat(stamp);label=date.strftime("%d.%m %H:%M")
    except ValueError:label=stamp[:16]
    d.text(coords(4,1),place.label[:45],font=title,fill="white")
    d.text(coords(4,15),f"MODEL FORECAST {label} UTC / Z{z}",font=font,fill="#c9e6ef")
    d.text(coords(300,15),"N",font=font,fill="white")
    d.polygon([coords(312,15),coords(309,23),coords(315,23)],fill="white")
    d.text(coords(4,219),"Cloud: gray | mm/h:",font=font,fill="#e1e9e9")
    for x,label,col in zip((116,161,205,252),(".1-.5",".5-2","2-5","5+"),(v[1] for v in RAIN_COLORS)):
        d.rectangle(coords(x,221,x+8,228),fill=col)
        d.text(coords(x+10,219),label,font=font,fill="white")
    d.text(coords(4,230),"Open-Meteo | wind TO (km/h)" if arrows else "Open-Meteo | gray hatch: unavailable",font=font,fill="#c4d2d3")
    return png_bytes(img),seen,wind_count
