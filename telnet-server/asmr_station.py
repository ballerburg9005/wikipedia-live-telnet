"""A small, native text-mode ASMR station. No media downloading or inference.

The official channel feed supplies titles, dates, and thumbnails. Only inspect
caption tracks exposed to an unauthenticated, playable YouTube watch page. A
short source-attributed preview is not a full transcript. Never try to bypass a
sign-in/playability restriction or turn a description into fabricated captions.
"""
import asyncio
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import aiohttp

from retrieval import web_session

CHANNEL_ID = "UCFsmoWCbExiMFwkKaVmEyvg"
CHANNEL_NAME = "Rapunzel ASMR"
CHANNEL_URL = "https://www.youtube.com/@RapunzelASMR"
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL_ID
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
NS = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
MAX_VIDEOS = 15
CAPTION_WORDS = 25
CACHE_TTL = 600
_feed_cache = (0.0, ())
_caption_cache = {}
_feed_lock = asyncio.Lock()
_caption_slots = asyncio.Semaphore(2)

# Original ambient text, not a quotation, transcript, or impersonation.
INTERLUDE = (
    "TTY ASMR / original station interlude",
    "[soft key clicks]",
    "...",
    "[paper gently rustles]",
    "[a quiet pause]",
    "[two very light taps on the terminal]",
    "...",
    "[the cursor blinks]",
)

@dataclass(frozen=True)
class Video:
    ident: str
    title: str
    published: str
    @property
    def url(self):
        return "https://www.youtube.com/watch?v=" + self.ident
    @property
    def thumbnail(self):
        return "https://i.ytimg.com/vi/" + self.ident + "/hqdefault.jpg"

def clean_text(value, limit=200):
    return " ".join(str(value or "").split())[:limit]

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
        result.append(Video(ident, title, published))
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

def caption_excerpt(raw):
    """Read a small timestamped preview from public XML, JSON3 or VTT."""
    cues = []
    try:
        stripped = raw.lstrip("\ufeff \n\t\r")
        if stripped.startswith("{"):
            for event in json.loads(stripped).get("events", [])[:150]:
                cues.append((float(event.get("tStartMs", 0))/1000,
                             "".join(s.get("utf8", "") for s in event.get("segs", []))))
        elif stripped.startswith("WEBVTT"):
            for match in re.finditer(r"(?m)^(?:(\d+):)?(\d{2}):(\d{2})(?:\.\d+)?.*-->[^\n]*\n([^\n]+)", stripped):
                h,m,s,caption = match.groups()
                cues.append((int(h or 0)*3600+int(m)*60+int(s),re.sub(r"<[^>]*>","",caption)))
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
    lines, remaining, previous = [], CAPTION_WORDS, ""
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
        if remaining <= 0 or len(lines) >= 8:
            break
    return lines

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
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, TypeError, KeyError):
            result = ("Public captions are currently unavailable.", [])
        if len(_caption_cache) >= 48:
            _caption_cache.pop(next(iter(_caption_cache)))
        _caption_cache[video.ident] = (time.monotonic(), result)
        return result

async def video_card(video):
    note, lines = await captions(video)
    content = [video.title, CHANNEL_NAME]
    if video.published:
        content.append("Published: " + video.published[:10])
    content.extend(["", note, *lines, ""])
    if lines:
        content.append("Short preview only; full video at source.")
    else:
        content.extend(INTERLUDE)
        content.extend(["", "(Station-generated text, not video dialogue.)"])
    content.extend(["", "Source:", video.url])
    return content
