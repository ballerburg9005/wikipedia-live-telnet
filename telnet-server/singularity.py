"""Read-only native reader for Singularity Index's public CSV exports."""
import asyncio
import csv
import io
import math
import re
import time
from itertools import islice
from urllib.parse import urlsplit
import aiohttp
from retrieval import Source, validate_url, web_session

BASE="https://singularity-index.org/"
EXPORTS={"trends":"inflections.csv","hockey":"hockey-sticks.csv","flat":"nulls.csv",
         "current":"current-year.csv","tokens":"openrouter-monthly.csv","all":"chart-review.csv"}
MAX_BYTES=512*1024
CACHE_TTL=900
_cache={}
_locks={k:asyncio.Lock() for k in EXPORTS}

def field(row, key, limit=900):
    return re.sub(r"\s+"," ",str(row.get(key) or "")).strip()[:limit]

def number(value):
    try:
        n=float(value)
        return format(n,",.6g") if math.isfinite(n) else "-"
    except (TypeError,ValueError):return "-"

def source_links(row, key, export):
    links=[("Singularity Index dashboard",BASE)]
    value=field(row,key,2048)
    try:
        validate_url(value)
        if value!=BASE:links.insert(0,("Original data source",value))
    except (ValueError,TypeError):pass
    return links

def parse_csv(raw):
    if isinstance(raw,bytes):
        if len(raw)>MAX_BYTES:raise ValueError("CSV too large")
        raw=raw.decode("utf-8-sig")
    reader=csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames or len(reader.fieldnames)>140:raise ValueError("Unexpected columns")
    return [r for r in islice(reader,401) if None not in r][:400]

async def load(kind):
    previous=_cache.get(kind)
    if previous and time.monotonic()-previous[0]<CACHE_TTL:return previous[1],False
    async with _locks[kind]:
        previous=_cache.get(kind)
        if previous and time.monotonic()-previous[0]<CACHE_TTL:return previous[1],False
        try:
            url=BASE+EXPORTS[kind]
            async with web_session() as session:
                # The exports are a small fixed allowlist, not arbitrary URLs.
                async with session.get(url,allow_redirects=False) as response:
                    response.raise_for_status()
                    if response.status!=200 or response.content_type not in ("text/csv","text/plain","application/octet-stream"):
                        raise ValueError("Unexpected export")
                    if response.content_length and response.content_length>MAX_BYTES:raise ValueError("CSV too large")
                    data=bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        data.extend(chunk)
                        if len(data)>MAX_BYTES:raise ValueError("CSV too large")
            rows=await asyncio.to_thread(parse_csv,bytes(data))
            if not rows:raise ValueError("Empty export")
            _cache[kind]=(time.monotonic(),rows)
            return rows,False
        except (ValueError,UnicodeError,csv.Error,aiohttp.ClientError,asyncio.TimeoutError):
            if previous:return previous[1],True
            return [],False

def overview():
    return Source("Singularity Index / AI and society",BASE,
        "Independent indicator collection on changes in science, software, labor, business and AI after ChatGPT. "
        "Browse the publisher's statistical comparisons, sustained trend changes, unchanged measures, and current-year data. "
        "A trend or correlation alone does not establish that AI caused it; this is a research resource for AGI/ASI discussions, not a measure of artificial general intelligence. Estimates and incomplete periods remain labeled. "
        "Use Enter for the datasets or :index <indicator> to search.",
        [("Changes after ChatGPT / ranked comparisons",":index trends"),
         ("Sustained rises and falls",":index hockey"),
         ("Measures that stayed flat",":index flat"),
         ("Current-year estimates and partial readings",":index current"),
         ("OpenRouter monthly token observations",":index tokens"),
         ("All reviewed indicators",":index all"),
         ("About the publisher and project",BASE+"about.html")],
        publisher="Singularity Index",kind="indicator",opened=True,priority=12)

def row_source(kind,row):
    title=field(row,"title" if kind in ("trends","hockey") else "Indicator",180)
    if not title:return None
    lines=[]
    def add(label,key,fmt=False):
        val=field(row,key)
        if val:lines.append(label+": "+(number(val) if fmt else val))
    if kind=="trends":
        for label,key,fmt in [("Observation through","through",False),("Publisher classification","status",False),("Latest reading","actual",True),("Expected from prior trend","expected",True),("Reading unit","source_unit",False),("Gap vs expected","gap",True),("Gap unit","unit",False),("Trend bend","bend",False),("Source state","source_state",False),("Caveat","caveat",False),("Method note","reason",False),("Source","source",False)]:add(label,key,fmt)
        links=source_links(row,"url",kind)
    elif kind=="hockey":
        for label,key in [("Publisher rank","rank"),("Direction","direction"),("Result","result"),("Window","window"),("Observation through","through"),("Bend","bend"),("Rank score","score"),("First reading period","first"),("Last reading period","last")]:add(label,key)
        links=[("Indicator details",":index "+title),("Singularity Index dashboard",BASE)]
    elif kind=="flat":
        for label,key in [("Publisher result","Result"),("Unit","Unit"),("Last year","Last year"),("Change from 2022","Change from 2022"),("Change unit","Change unit"),("Tolerance","Tolerance (+/-)"),("Definition","Definition"),("Interpretation","Interpretation"),("Limitations","Limitations")]:add(label,key)
        points=[(k,v) for k,v in row.items() if isinstance(k,str) and re.fullmatch(r"\d{4}",k) and v]
        lines+=["","Recent annual observations:"]+[k+"  "+number(v) for k,v in points[-12:]]
        links=source_links(row,"Source link",kind)
    elif kind=="current":
        for label,key in [("Period","Period"),("Status","Status"),("As of","As of"),("Value","Value"),("Unit","Unit"),("Last complete period","Last complete period"),("Method","Method")]:add(label,key)
        links=source_links(row,"Source",kind)
    else:
        for label,key in [("Selection","Selection"),("Publisher score / 100","Score / 100"),("First period","First period"),("Last period","Last period"),("Definition","Definition"),("Editorial assessment","Editorial assessment"),("Review","Review"),("Limitations","Limitations"),("Screen","Screen"),("Screen explanation","Screen explanation"),("Source","Source")]:add(label,key)
        links=source_links(row,"Source",kind)
    lines+=["","Publisher analysis; changes do not prove causation."]
    if kind!="all":links.append(("Search all reviewed indicators",":index "+title))
    return Source(title,BASE+EXPORTS[kind],"\n".join(lines),links,publisher="Singularity Index",kind="indicator",opened=True)

def tokens_source(rows):
    lines=["Monthly coverage is the provider's daily top-50 dataset, not all OpenRouter traffic.",
           "Total: trillions of tokens; share: percentage using open models.","","Month    Total T      Open %   Days"]
    for row in rows[-36:]:
        lines.append(f"{field(row,'Month',7):7}  {number(row.get('Total tokens (trillions)')):>10}  {number(row.get('Open model share (%)')):>10}  {field(row,'Days observed',3)}/{field(row,'Days in month',3)}")
    values=[]
    for row in rows[-36:]:
        try:
            n=float(row.get("Total tokens (trillions)",""))
            if math.isfinite(n) and n>=0:values.append((field(row,"Month",7),n))
        except (ValueError,TypeError):pass
    if values and (maximum:=max(n for _,n in values))>0:
        lines+=["","Monthly totals / zero baseline","Scale: 20 marks = "+number(maximum)+" T"]
        for month,n in values:
            lines.append(month+" | "+"#"*min(20,round(20*n/maximum)))
    links=source_links(rows[-1],"Source","tokens")
    return Source("OpenRouter / monthly tokens",BASE+EXPORTS["tokens"],"\n".join(lines),links,publisher="Singularity Index",kind="indicator",opened=True)

async def singularity_sources(query=""):
    term=query.strip()[:300]
    if not term:return [overview()]
    kind=term.casefold() if term.casefold() in EXPORTS else "all"
    rows,stale=await load(kind)
    if not rows:return []
    if kind=="tokens":out=[tokens_source(rows)]
    else:
        if kind=="all":
            if term.casefold()!="all":
                terms=re.findall(r"\w+",term.casefold())
                rows=[r for r in rows if all(t in (field(r,"Indicator")+" "+field(r,"Definition")+" "+field(r,"Editorial assessment")).casefold() for t in terms)]
            else:rows=rows[:400]
        out=[s for r in rows[:400] if (s:=row_source(kind,r))]
    if stale:
        for s in out:s.text="Cached export (publisher temporarily unavailable).\n"+s.text
    return out

def is_dashboard(url):
    try:
        p=urlsplit(url)
        return p.scheme in ("https","http") and p.hostname=="singularity-index.org" and p.path in ("","/") and not p.fragment
    except ValueError:return False
