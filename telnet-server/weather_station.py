"""Small public weather station. Location names are supplied by the caller."""
import asyncio
import json
import math
import time
from dataclasses import dataclass
import aiohttp
from retrieval import fetch, web_session

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
CODES = {0:"Clear",1:"Mostly clear",2:"Partly cloudy",3:"Overcast",45:"Fog",48:"Freezing fog",51:"Light drizzle",53:"Drizzle",55:"Heavy drizzle",56:"Freezing drizzle",57:"Freezing drizzle",61:"Light rain",63:"Rain",65:"Heavy rain",66:"Freezing rain",67:"Freezing rain",71:"Light snow",73:"Snow",75:"Heavy snow",77:"Snow grains",80:"Rain showers",81:"Rain showers",82:"Heavy showers",85:"Snow showers",86:"Heavy snow showers",95:"Thunderstorm",96:"Thunderstorm/hail",99:"Thunderstorm/hail"}
@dataclass(frozen=True)
class Place:
    label: str
    latitude: float
    longitude: float

_cache={}
_lock=asyncio.Lock()

def valid_number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def number(x,unit="",digits=0):
    return f"{x:.{digits}f}{unit}" if valid_number(x) else "--"

def parse_places(raw, qualifier=""):
    doc=json.loads(raw);out=[]
    for row in doc.get("results",[])[:20]:
        if qualifier:
            region=" ".join(str(row.get(k) or "") for k in ("admin1","admin2","admin3","country","country_code")).casefold()
            if qualifier.casefold() not in region:continue
        lat,lon=row.get("latitude"),row.get("longitude")
        if not valid_number(lat) or not valid_number(lon) or not -90<=lat<=90 or not -180<=lon<=180:continue
        label=", ".join(dict.fromkeys(" ".join(str(row.get(k) or "").split())[:65] for k in ("name","admin1","country") if row.get(k)))
        if label:out.append(Place(label,lat,lon))
    return out[:8]

async def places(query):
    query,_,qualifier=query.partition(",")
    query=query.strip();qualifier=qualifier.strip()
    if not query:return []
    try:
        async with web_session() as session:
            raw,_=await fetch(session,GEO,{"name":query[:100],"count":20 if qualifier else 8,"language":"en","format":"json",**({"countryCode":qualifier.upper()} if len(qualifier)==2 and qualifier.isalpha() else {})})
        return parse_places(raw,qualifier)
    except (ValueError,TypeError,KeyError,AttributeError,aiohttp.ClientError,asyncio.TimeoutError):return []

def direction(value):
    if not valid_number(value):return "--"
    return ("N","NE","E","SE","S","SW","W","NW")[int((value+22.5)%360//45)]

def windy_url(place):
    lat,lon=place.latitude,place.longitude
    return f"https://www.windy.com/{lat:.3f}/{lon:.3f}?wind,{lat:.3f},{lon:.3f},7"

def hourly_values(doc):
    hourly=doc.get("hourly",{})
    times=hourly.get("time",[])
    start=doc.get("current",{}).get("time","")
    def get(key,i):
        values=hourly.get(key,[])
        return values[i] if isinstance(values,list) and i<len(values) else None
    result=[]
    for i,stamp in enumerate(times):
        if not isinstance(stamp,str) or stamp<start[:13]+":00":continue
        result.append((stamp,get("wind_speed_10m",i),get("wind_gusts_10m",i),get("wind_direction_10m",i),get("precipitation",i)))
        if len(result)==24:break
    return result

def wind_lines(place,doc):
    rows=hourly_values(doc)
    lines=[place.label,"WIND / PRECIPITATION - NEXT 24H",str(doc.get("timezone","Local time")),"From / speed / gust / rain (km/h, mm)",""]
    for stamp,speed,gust,bearing,rain in rows[::3]:
        lines.append(stamp[5:16].replace("T"," ")+" "+direction(bearing)+" "+number(speed)+"/"+number(gust)+"  "+number(rain,"",1))
    if not rows:lines.append("Hourly model data unavailable.")
    return lines+["","Open-Meteo model data. Wind from indicated direction.","Windy map (external):",windy_url(place)]

def forecast_lines(place,doc):
    current=doc.get("current",{});daily=doc.get("daily",{})
    zone=str(doc.get("timezone","local time"))[:80]
    if not current and not daily:return []
    lines=[place.label,"WEATHER / MODEL FORECAST",str(current.get("time","")).replace("T"," ")+" "+zone,
           str(CODES.get(current.get("weather_code"),"Conditions unavailable")),
           "Temperature "+number(current.get("temperature_2m")," C",1),
           "Humidity "+number(current.get("relative_humidity_2m"),"%"),
           "Wind "+direction(current.get("wind_direction_10m"))+" "+number(current.get("wind_speed_10m")," km/h")+" | Gusts "+number(current.get("wind_gusts_10m")," km/h"),
           "Precipitation "+number(current.get("precipitation")," mm",1),
           "Pressure "+number(current.get("surface_pressure")," hPa"),
           "", "7-DAY OUTLOOK"]
    def val(key,i):
        values=daily.get(key,[])
        return values[i] if isinstance(values,list) and i<len(values) else None
    for i,day in enumerate(daily.get("time",[])[:7]):
        lines += [str(day)[:10]+"  "+str(CODES.get(val("weather_code",i),"--")),
                  "  "+number(val("temperature_2m_min",i)," C")+" / "+number(val("temperature_2m_max",i)," C")+" | rain "+number(val("precipitation_probability_max",i),"%")]
    lines+=["","Open-Meteo / model estimates, not official warnings.","https://open-meteo.com/"]
    return lines

async def forecast_document(place):
    key=(round(place.latitude,4),round(place.longitude,4))
    async with _lock:
        item=_cache.get(key)
        if item and time.monotonic()-item[0]<600:return item[1]
        try:
            async with web_session() as session:
                raw,_=await fetch(session,FORECAST,{"latitude":key[0],"longitude":key[1],
                    "current":"temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,surface_pressure",
                    "hourly":"wind_speed_10m,wind_gusts_10m,wind_direction_10m,precipitation",
                    "daily":"weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
                    "timezone":"auto","forecast_days":7})
            doc=json.loads(raw);lines=forecast_lines(place,doc)
            if lines:
                if len(_cache)>=64:_cache.pop(next(iter(_cache)))
                _cache[key]=(time.monotonic(),doc)
            return doc if lines else {}
        except (ValueError,TypeError,KeyError,AttributeError,aiohttp.ClientError,asyncio.TimeoutError):return {}

async def forecast(place):
    return forecast_lines(place,await forecast_document(place))
