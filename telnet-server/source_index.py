"""Small relevance-ranked publisher index; no accounts or paid search APIs."""
import asyncio
import json
import time
from datetime import datetime, timezone
from email.utils import format_datetime
from urllib.parse import urljoin, urlsplit
import aiohttp
from bs4 import BeautifulSoup
from retrieval import Source, fetch, parse_feed, validate_url, relevance, web_session

FEEDS=(
    ("LifeArchitect", "https://lifearchitect.ai/feed/"),
    ("METR", "https://metr.org/feed.xml"),
    ("Reclaim The Net", "https://reclaimthenet.org/feed"),
    ("EarthSky", "https://earthsky.org/feed/"),
    ("Information Processing", "https://stevehsu.substack.com/feed"),
)
_cache={}
_lock=asyncio.Lock()

async def indexed_sources():
    # Keep a bounded, shared cache; retry failed endpoints sooner.
    now=time.monotonic()
    if all(u in _cache and now-_cache[u][0]<600 for _,u in FEEDS) and "life-pages" in _cache and now-_cache["life-pages"][0]<600:
        return [s for _,items in _cache.values() for s in items]
    async with _lock:
        now=time.monotonic()
        async def feed(session,name,url):
            if url in _cache and now-_cache[url][0]<600:return
            try:
                if name=="LifeArchitect":
                    from knowledge import parse_life_posts
                    raw,_=await fetch(session,"https://lifearchitect.ai/wp-json/wp/v2/posts",{"per_page":"20","_fields":"title,link,date_gmt,excerpt,content"})
                    items=parse_life_posts(raw)
                else:
                    raw,_=await fetch(session,url)
                    items=parse_feed(raw,url,limit=35)
                items=[s for s in items if name!="METR" or (urlsplit(s.url).hostname=="metr.org" and urlsplit(s.url).path.startswith(("/blog/","/notes/")))]
                for s in items:s.publisher=name;s.priority=10
                if items:_cache[url]=(now,items)
                else:_cache[url]=(now-480,_cache.get(url,(0,[]))[1])
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):
                _cache[url]=(now-480,_cache.get(url,(0,[]))[1])
        async def life_pages(session):
            if "life-pages" in _cache and now-_cache["life-pages"][0]<600:return
            try:
                raw,final=await fetch(session,"https://lifearchitect.ai/asi/")
                soup=BeautifulSoup(raw,"html.parser")
                title=soup.title.get_text(" ",strip=True)
                items=[Source(title,final,"Artificial superintelligence (ASI) indicators; AI development and AGI research.",publisher="LifeArchitect",snippet_only=True,priority=10)]
                for a in soup.select("a[href]"):
                    url=urljoin(final,a["href"]);label=a.get_text(" ",strip=True)
                    if urlsplit(url).hostname!="lifearchitect.ai" or url in {x.url for x in items} or len(label)<14 or not urlsplit(url).path.strip("/") or urlsplit(url).path.startswith(("/wp-","/category/","/tag/")):continue
                    try:validate_url(url)
                    except ValueError:continue
                    items.append(Source(label[:200],url,label[:500],publisher="LifeArchitect",snippet_only=True,priority=10))
                    if len(items)>=70:break
                _cache["life-pages"]=(now,items)
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,AttributeError):
                _cache["life-pages"]=(now-480,_cache.get("life-pages",(0,[]))[1])
        async with web_session() as session:
            await asyncio.gather(*(feed(session,n,u) for n,u in FEEDS),life_pages(session))
    return [s for _,items in _cache.values() for s in items]

async def curated(query,news=False):
    from dataclasses import replace
    sources=await indexed_sources()
    if not news:
        from singularity import overview
        sources=sources+[overview()]
    # Do not advertise undated reference pages as news.
    return [replace(s,links=list(s.links),images=list(s.images)) for s in sources if relevance(s,query) and (not news or s.published)]

def parse_hn(raw):
    out=[]
    try: hits=json.loads(raw).get("hits",[])
    except (ValueError,AttributeError):return []
    if not isinstance(hits,list):return []
    for h in hits[:30]:
        if not isinstance(h,dict):continue
        title=h.get("title"); ident=str(h.get("objectID",""))
        if not isinstance(title,str) or not title or not ident.isdigit():continue
        thread="https://news.ycombinator.com/item?id="+ident
        url=h.get("url") or thread
        try:validate_url(url)
        except (ValueError,TypeError):continue
        try:date=format_datetime(datetime.fromtimestamp(h["created_at_i"],timezone.utc))
        except (ValueError,TypeError,OverflowError,OSError,KeyError):date=""
        excerpt=BeautifulSoup(h["story_text"],"html.parser").get_text(" ",strip=True) if isinstance(h.get("story_text"),str) and h["story_text"] else title
        out.append(Source(title[:300],url,excerpt[:1500],links=[("Hacker News discussion",thread)],publisher=(urlsplit(url).hostname or "Hacker News") if url!=thread else "Hacker News",published=date,snippet_only=True,kind="feed",priority=2))
    return out
