"""A small, native text-mode ASMR station. No media downloading or inference.

The official channel feed supplies titles, dates, and thumbnails. Only inspect
caption tracks and the independently exposed Show Transcript control on the
normal public watch page. Never bypass sign-in, or turn a description into
fabricated captions. Fall back to clearly attributed source chapters.
"""
import asyncio
import json
import os
import stat
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit, urlencode

import aiohttp

from retrieval import web_session

CHANNEL_ID = "UCFsmoWCbExiMFwkKaVmEyvg"
CHANNEL_NAME = "Rapunzel ASMR"
CHANNEL_URL = "https://www.youtube.com/@RapunzelASMR"
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL_ID
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
NS = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}
MAX_VIDEOS = 15
CAPTION_WORDS = 25
CACHE_TTL = 600
_feed_cache = (0.0, ())
_caption_cache = {}
_feed_lock = asyncio.Lock()
_caption_slots = asyncio.Semaphore(2)

@dataclass(frozen=True)
class Video:
    ident: str
    title: str
    published: str
    chapters: tuple = ()
    @property
    def url(self):
        return "https://www.youtube.com/watch?v=" + self.ident
    @property
    def thumbnail(self):
        return "https://i.ytimg.com/vi/" + self.ident + "/hqdefault.jpg"

def clean_text(value, limit=200):
    return " ".join(str(value or "").split())[:limit]

def publisher_chapters(description):
    """Actual timestamped chapter labels from the channel's own feed."""
    result = []
    for line in description.splitlines()[:300]:
        match = re.match(r"^\s*((?:\d{1,2}:)?\d{1,2}:\d{2})\s*[-–—]?\s+(\S.*)$",line)
        if not match:
            continue
        stamp,label=match.groups()
        if int(stamp.split(":")[-1]) >= 60:
            continue
        result.append("["+stamp+"] "+clean_text(label,140))
        if len(result) >= 60:
            break
    return tuple(result)

def parse_video_feed(raw):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("Unexpected XML declarations")
    try:root = ET.fromstring(raw)
    except ET.ParseError as exc:raise ValueError("Invalid channel feed") from exc
    result, seen = [], set()
    for entry in root.findall("atom:entry", NS):
        ident = entry.findtext("yt:videoId", "", NS)
        channel = entry.findtext("yt:channelId", "", NS)
        title = clean_text(entry.findtext("atom:title", "", NS))
        published = clean_text(entry.findtext("atom:published", "", NS), 32)
        if channel != CHANNEL_ID or not VIDEO_ID.fullmatch(ident) or not title or ident in seen:
            continue
        seen.add(ident)
        description=entry.findtext("media:group/media:description","",NS)
        result.append(Video(ident, title, published, publisher_chapters(description)))
        if len(result) >= MAX_VIDEOS:
            break
    return tuple(result)

async def fetch_public(session, url, max_bytes):
    """Fixed HTTPS YouTube endpoints; checked DNS, no cookies or redirects."""
    p = urlsplit(url)
    if (p.scheme != "https" or p.hostname != "www.youtube.com" or
        p.username or p.password or p.port not in (None, 443) or
        p.path not in ("/feeds/videos.xml", "/watch", "/api/timedtext")):
        raise ValueError("Unexpected YouTube address")
    async with session.get(url, allow_redirects=False, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/133.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }) as response:
        if response.status != 200:
            raise ValueError("YouTube public resource unavailable")
        raw = bytearray()
        async for part in response.content.iter_chunked(16384):
            raw.extend(part)
            if len(raw) > max_bytes:
                raise ValueError("YouTube response too large")
        return raw.decode("utf-8", "replace")

async def videos(query=""):
    global _feed_cache
    async with _feed_lock:
        if time.monotonic() - _feed_cache[0] >= CACHE_TTL or not _feed_cache[1]:
            async with web_session() as session:
                raw = await fetch_public(session, FEED, 128 * 1024)
            items = parse_video_feed(raw)
            if items:
                _feed_cache = (time.monotonic(), items)
        items = _feed_cache[1]
    term = query.strip().casefold()
    return [v for v in items if not term or term == v.ident.casefold() or term in v.title.casefold()]

def exposed_caption_track(html, video_id):
    """Return only an English (or first public) track from a playable page."""
    match = re.search(r'(?:var |window\[")?ytInitialPlayerResponse(?:"\])?\s*=\s*', html)
    if not match:
        return None, "Public caption metadata unavailable."
    try:
        player = json.JSONDecoder().raw_decode(html[match.end():])[0]
        if not isinstance(player, dict):
            return None, "Public caption metadata unavailable."
        if player.get("playabilityStatus", {}).get("status") != "OK":
            return None, "YouTube requires sign-in or restricts playback here; captions unavailable."
        if player.get("videoDetails", {}).get("videoId") != video_id:
            return None, "Video metadata could not be verified."
        tracks = player.get("captions", {}).get("playerCaptionsTracklistRenderer", {}).get("captionTracks", [])
        valid = []
        for track in tracks[:30]:
            url = track.get("baseUrl", "")
            p = urlsplit(url)
            q = parse_qs(p.query)
            if (p.scheme == "https" and p.hostname == "www.youtube.com" and p.path == "/api/timedtext"
                and p.port in (None, 443) and not p.username and not p.password
                and q.get("v") == [video_id]):
                valid.append(track)
        if not valid:
            return None, "No public caption track was exposed."
        valid.sort(key=lambda t: (not str(t.get("languageCode", "")).startswith("en"), t.get("kind") == "asr"))
        return valid[0], ""
    except (ValueError, TypeError, AttributeError, KeyError):
        return None, "Public caption metadata unavailable."

def parse_cues(raw):
    """Read timestamped cues from public XML, JSON3, VTT or SRT."""
    cues = []
    try:
        stripped = raw.lstrip("\ufeff \n\t\r")
        if stripped.startswith("{"):
            for event in json.loads(stripped).get("events", [])[:150]:
                cues.append((float(event.get("tStartMs", 0))/1000,
                             "".join(s.get("utf8", "") for s in event.get("segs", []))))
        elif stripped.startswith("WEBVTT") or "-->" in stripped[:250]:
            for block in re.split(r"\n\s*\n",stripped.replace("\r\n","\n"))[:5000]:
                lines=block.splitlines()
                for i,line in enumerate(lines):
                    match=re.match(r"^(?:(\d+):)?(\d{2}):(\d{2})[.,]\d+\s*-->[^\n]*$",line)
                    if match:
                        h,m,sec=match.groups()
                        text=" ".join(lines[i+1:])
                        cues.append((int(h or 0)*3600+int(m)*60+int(sec),re.sub(r"<[^>]*>","",text)))
                        break
        else:
            if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", stripped, re.I):
                return []
            root = ET.fromstring(stripped)
            for e in root.iter():
                if e.tag in ("text","p"):
                    second = float(e.get("start")) if e.get("start") is not None else float(e.get("t",0))/1000
                    cues.append((second,"".join(e.itertext())))
    except (ValueError, TypeError, AttributeError, ET.ParseError):
        return []
    return cues

def format_cues(cues,words=CAPTION_WORDS,limit=8):
    lines, remaining, previous = [], words, ""
    for seconds, value in cues:
        text = clean_text(value,400)
        if not text or text == previous or not 0 <= seconds < 86400:
            continue
        previous = text
        words = text.split()
        preview = " ".join(words[:remaining])
        if preview:
            second = int(seconds)
            lines.append(f"[{second//60:02d}:{second%60:02d}] " + preview)
            remaining -= min(remaining,len(words))
        if remaining <= 0 or len(lines) >= limit:
            break
    return lines

def caption_excerpt(raw):
    return format_cues(parse_cues(raw))

def authorized_captions(video):
    """Administrator-provided authorized .vtt/.srt; no arbitrary user paths."""
    root=os.environ.get("ASMR_CAPTION_DIR")
    if not root or not VIDEO_ID.fullmatch(video.ident):return []
    for ext in (".vtt",".srt"):
        try:
            fd=os.open(os.path.join(root,video.ident+ext),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as f:
                info=os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size>512*1024:continue
                raw=f.read(512*1024+1)
            if len(raw)>512*1024:continue
            lines=format_cues(parse_cues(raw.decode("utf-8-sig","replace")),words=5000,limit=400)
            if lines:return lines
        except (OSError,ValueError):continue
    return []

def find_items(obj,key):
    todo=[obj]
    for _ in range(60000):
        if not todo:break
        x=todo.pop()
        if isinstance(x,dict):
            if key in x:yield x
            todo.extend(reversed(list(x.values())))
        elif isinstance(x,list):todo.extend(reversed(x))

def exposed_transcript_request(html, video_id):
    """Use only the separately exposed Show Transcript control."""
    marker=re.search(r'(?:var |window\[")?ytInitialData(?:"\])?\s*=\s*',html)
    if not marker:return None
    try:
        data=json.JSONDecoder().raw_decode(html[marker.end():])[0]
        current=data.get("currentVideoEndpoint",{}).get("watchEndpoint",{}).get("videoId")
        if current and current!=video_id:return None
        section=next(find_items(data,"videoDescriptionTranscriptSectionRenderer"),None)
        if not section:return None
        parent=next(find_items(section["videoDescriptionTranscriptSectionRenderer"],"getTranscriptEndpoint"),None)
        if not parent:return None
        if parent.get("commandMetadata",{}).get("webCommandMetadata",{}).get("apiUrl")!="/youtubei/v1/get_transcript":return None
        params=parent["getTranscriptEndpoint"].get("params","")
        if not isinstance(params,str) or not re.fullmatch(r"[A-Za-z0-9_%+/=-]{1,2048}",params):return None
        cfg={}
        for match in list(re.finditer(r"ytcfg\.set\(",html))[:20]:
            try:
                payload=json.JSONDecoder().raw_decode(html[match.end():])[0]
                if isinstance(payload,dict):cfg.update(payload)
            except ValueError:pass
        api_key=cfg.get("INNERTUBE_API_KEY","")
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,80}",api_key):return None
        client=cfg.get("INNERTUBE_CONTEXT",{}).get("client",{})
        version=client.get("clientVersion","")
        if client.get("clientName")!="WEB" or not re.fullmatch(r"[0-9.]{3,48}",version):return None
        allowed={"clientName","clientVersion","hl","gl","visitorData","userAgent","osName","osVersion","platform","browserName","browserVersion","utcOffsetMinutes","timeZone","screenWidthPoints","screenHeightPoints","screenPixelDensity","originalUrl"}
        context={"client":{k:v for k,v in client.items() if k in allowed and isinstance(v,(str,int,float,bool))}}
        if len(json.dumps(context))>8000:return None
        return api_key,params,context,version
    except (ValueError,TypeError,AttributeError,KeyError):return None

async def read_public_transcript(session,html,video):
    request=exposed_transcript_request(html,video.ident)
    if not request:return []
    api_key,params,context,version=request
    url="https://www.youtube.com/youtubei/v1/get_transcript?"+urlencode({"key":api_key,"prettyPrint":"false"})
    headers={"Origin":"https://www.youtube.com","Referer":video.url,"X-Youtube-Client-Name":"1",
             "X-Youtube-Client-Version":version,"Accept-Language":"en-US,en;q=0.9"}
    try:
        async with session.post(url,json={"context":context,"params":params},headers=headers,allow_redirects=False) as response:
            if response.status!=200:return []
            buf=bytearray()
            async for chunk in response.content.iter_chunked(16384):
                buf.extend(chunk)
                if len(buf)>2*1024*1024:return []
        data=json.loads(buf)
        cues=[]
        for item in find_items(data,"transcriptSegmentRenderer"):
            segment=item["transcriptSegmentRenderer"]
            snippet=segment.get("snippet",{})
            text="".join(run.get("text","") for run in snippet.get("runs",[])) or snippet.get("simpleText","")
            cues.append((float(segment.get("startMs",0))/1000,text))
            if len(cues)>=150:break
        return format_cues(cues)
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,AttributeError,KeyError):return []

async def captions(video):
    if not VIDEO_ID.fullmatch(video.ident):
        return "Invalid video identifier.", []
    async with _caption_slots:
        cached = _caption_cache.get(video.ident)
        if cached and time.monotonic() - cached[0] < CACHE_TTL:
            return cached[1]
        try:
            async with web_session() as session:
                html = await fetch_public(session, video.url, 4 * 1024 * 1024)
                track, reason = exposed_caption_track(html, video.ident)
                if track:
                    raw = await fetch_public(session, track["baseUrl"], 512 * 1024)
                    lines = caption_excerpt(raw)
                    lang = clean_text(track.get("languageCode"),16) or "unknown"
                    note = "Public caption preview (" + lang + (", automatic" if track.get("kind") == "asr" else "") + "):"
                    result = (note, lines) if lines else ("Public captions did not return readable text.", [])
                else:
                    result = (reason, [])
                if not result[1]:
                    transcript=await read_public_transcript(session,html,video)
                    if transcript:result=("Public transcript preview (YouTube):",transcript)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, TypeError, KeyError):
            result = ("Public captions are currently unavailable.", [])
        if len(_caption_cache) >= 48:
            _caption_cache.pop(next(iter(_caption_cache)))
        _caption_cache[video.ident] = (time.monotonic(), result)
        return result

async def video_card(video):
    supplied=await asyncio.to_thread(authorized_captions,video)
    note, lines = ("Operator-supplied authorized captions:", supplied) if supplied else await captions(video)
    content = [video.title, CHANNEL_NAME]
    if video.published:
        content.append("Published: " + video.published[:10])
    content.extend(["", note, *lines, ""])
    if lines and not supplied:
        content.append("Short preview only; full video at source.")
    elif not lines and video.chapters:
        content.extend(["Source chapter notes (not spoken subtitles):",*video.chapters])
    elif not lines:
        content.append("No accessible captions or publisher chapter notes.")
    content.extend(["", "Source:", video.url])
    return content
