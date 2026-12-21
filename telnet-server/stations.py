"""Small, read-only research stations. No accounts, trading, or browser scripts."""
import asyncio
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from urllib.parse import quote, urljoin, urlsplit
from bs4 import BeautifulSoup
import aiohttp
from retrieval import Source, fetch, web_session, validate_url

CATALOG = 'https://library.kiwix.org/catalog/v2/entries'
BROWSE = 'https://browse.library.kiwix.org'
ARCHIVE_TOPICS = ['Computer Science Q&A', 'Physics', 'Mathematics', 'Electronics', 'Project Gutenberg', 'Wikibooks', 'Wikiversity', 'Medical', 'OpenStax']
NS = {'a':'http://www.w3.org/2005/Atom'}

async def catalog(query):
    async with web_session() as session:
        raw,_=await fetch(session,CATALOG,{'count':'24','lang':'eng','q':query[:120]})
    if re.search(r'<!DOCTYPE|<!ENTITY',raw,re.I):
        return []
    books=[]
    try: root=ET.fromstring(raw)
    except ET.ParseError: return []
    for e in root.findall('a:entry',NS):
        title=e.findtext('a:title','',NS)
        tags=e.findtext('a:tags','',NS)
        if '_ftindex:no' in tags or '_videos:yes' in tags:
            continue
        link=next((x.get('href','') for x in e.findall('a:link',NS) if x.get('type')=='text/html'),'')
        p=urlsplit(link)
        book=p.path.removeprefix('/content/').strip('/')
        if p.hostname not in ('browse.library.kiwix.org','library.kiwix.org') or not re.fullmatch(r'[\w.\-]{1,180}',book):
            continue
        books.append((title[:100],book,e.findtext('a:summary','',NS)[:400],e.findtext('a:updated','',NS)[:10]))
    return books[:15]

async def archive_search(book, query):
    if not re.fullmatch(r'[\w.\-]{1,180}',book):
        return []
    try:
        async with web_session() as session:
            raw,final=await fetch(session,BROWSE+'/search',{'books.name':book,'pattern':query[:180],'pageLength':'15'})
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):
        return await original_archive(book,query)
    soup=BeautifulSoup(raw,'html.parser')
    out=[]; seen=set()
    for a in soup.find_all('a',href=True):
        url=urljoin(final,a['href']); p=urlsplit(url)
        title=a.get_text(' ',strip=True)
        if p.hostname not in ('browse.library.kiwix.org','library.kiwix.org') or not p.path.startswith('/content/'+book+'/') or not title or url in seen:
            continue
        seen.add(url)
        out.append(Source(title[:180],url,'Archived result from '+book, snippet_only=True,kind='archive'))
    if out: return out[:15]
    # The hosted reader currently sometimes requires an interactive visit.
    # Do not impersonate that acknowledgement: connect to the original
    # project's public API where an equivalent collection is recognized.
    return await original_archive(book,query)

async def original_archive(book,query):
    out=[]
    match=re.match(r'([a-z0-9.-]+)\.stackexchange\.com_',book)
    if match or book.startswith(('stackoverflow.com_','superuser.com_','serverfault.com_')):
        site=match[1] if match else book.split('.com_',1)[0]
        async with web_session() as session:
            raw,_=await fetch(session,'https://api.stackexchange.com/2.3/search/advanced',{'site':site,'q':query[:180],'pagesize':'12','filter':'withbody','sort':'relevance'})
        doc=json.loads(raw)
        for e in doc.get('items',[]):
            url=e.get('link','')
            try: validate_url(url)
            except ValueError: continue
            from html import unescape
            body=BeautifulSoup(e.get('body',''),'html.parser').get_text('\n',strip=True)
            owner=e.get('owner',{}).get('display_name','Unknown')
            text='Original Stack Exchange question (live, not the Kiwix snapshot).\nAuthor: '+unescape(owner)+'\nScore: '+str(e.get('score','?'))+' | Answers: '+str(e.get('answer_count','?'))+'\n\n'+body[:15000]
            out.append(Source(unescape(e.get('title','Question')),url,text,links=[('Read answers (original public API)',':seanswers '+site+' '+str(e.get('question_id') or next((x for x in urlsplit(url).path.split('/') if x.isdigit()),''))),('Open original question',url)],kind='archive',opened=True))
    elif book.startswith(('wikibooks_en_','wikiversity_en_','wikisource_en_','wikipedia_en_','wiktionary_en_')):
        project=book.split('_',1)[0];base='https://en.'+project+'.org'
        async with web_session() as session:
            raw,_=await fetch(session,base+'/w/api.php',{'action':'query','format':'json','formatversion':'2','generator':'search','gsrsearch':query[:180],'gsrlimit':'8','prop':'extracts','explaintext':'1','exchars':'14000'})
        for e in json.loads(raw).get('query',{}).get('pages',[]):
            text=e.get('extract','');title=e.get('title','Page')
            if not text: continue
            url=base+'/wiki/'+quote(title.replace(' ','_'),safe='/')
            out.append(Source(title,url,'Original '+project+' (live, not the Kiwix snapshot).\n\n'+text,links=[('Open original page',url)],kind='archive',opened=True))
    return out[:12]

LIBRARY_COLLECTIONS = [
    ("Computer Science Q&A","cs.stackexchange.com_live"),
    ("Physics Q&A","physics.stackexchange.com_live"),
    ("Mathematics Q&A","math.stackexchange.com_live"),
    ("Electronics Q&A","electronics.stackexchange.com_live"),
    ("Project Gutenberg","gutenberg"),
    ("Wikibooks","wikibooks_en_live"),
    ("Wikiversity","wikiversity_en_live"),
    ("Biomedical literature","pubmed"),
    ("OpenStax textbooks","openstax"),
    ("Wikisource","wikisource_en_live"),
    ("Programming Q&A","stackoverflow.com_live"),
]

async def library_search(collection,query):
    if collection=="pubmed":
        from knowledge import science_search
        return await science_search("pubmed",query)
    if collection=="openstax":
        from retrieval import retrieve
        results=await retrieve(query+" OpenStax")
        return [s for s in results if (urlsplit(s.url).hostname or "").endswith("openstax.org")]
    if collection=="gutenberg":
        async with web_session() as session:
            raw,_=await fetch(session,"https://gutendex.com/books/",{"search":query[:180]})
        out=[]
        for book in json.loads(raw).get("results",[])[:12]:
            ident=book.get("id")
            if not isinstance(ident,int):continue
            url="https://www.gutenberg.org/ebooks/"+str(ident)
            authors=", ".join(a.get("name","") for a in book.get("authors",[]))
            links=[]
            for kind,link in book.get("formats",{}).items():
                if kind.startswith(("text/plain","text/html")):
                    try:validate_url(link)
                    except (ValueError,TypeError):continue
                    links.append(("Read "+kind,link))
            out.append(Source(book.get("title","Book"),url,"Author: "+authors+"\n\n"+", ".join(book.get("subjects",[]))[:1600],links=links+[("Project Gutenberg book record",url)],kind="archive",opened=True))
        return out
    return await original_archive(collection,query)

async def stack_answers(term):
    parts=term.split()
    if len(parts)!=2 or not re.fullmatch(r'[a-z0-9.-]{1,60}',parts[0]) or not parts[1].isdigit():return []
    site,qid=parts
    async with web_session() as session:
        raw,_=await fetch(session,'https://api.stackexchange.com/2.3/questions/'+qid+'/answers',{'site':site,'sort':'votes','order':'desc','pagesize':'6','filter':'withbody'})
    out=[]
    from html import unescape
    for e in json.loads(raw).get('items',[]):
        text=BeautifulSoup(e.get('body',''),'html.parser').get_text('\n',strip=True)
        aid=str(e.get('answer_id',''))
        if not aid.isdigit() or not text: continue
        # Stack API site parameter is abbreviated for Stack Overflow etc;
        # API response answer link may not be included. Use short canonical
        # network link on recognized sites only.
        hostname=site+'.stackexchange.com' if site not in ('stackoverflow','superuser','serverfault','askubuntu','mathoverflow') else {'askubuntu':'askubuntu.com','mathoverflow':'mathoverflow.net'}.get(site,site+'.com')
        url='https://'+hostname+'/a/'+aid
        author=unescape(e.get('owner',{}).get('display_name','Unknown'))
        title=('Accepted | ' if e.get('is_accepted') else '')+'Score '+str(e.get('score','?'))+' | '+author
        out.append(Source(title,url,'Original Stack Exchange answer (live). Author: '+author+'\n\n'+text[:18000],kind='archive',opened=True))
    return out

# A market display deliberately distinguishes futures (not physical spot),
# coins, indices and equity symbols, and never generates proxy prices.
ALIASES={'gold':'GC=F','silver':'SI=F','copper':'HG=F','platinum':'PL=F','palladium':'PA=F','oil':'CL=F',
         'bitcoin':'BTC-USD','btc':'BTC-USD','ethereum':'ETH-USD','eth':'ETH-USD','solana':'SOL-USD','sol':'SOL-USD',
         'apple':'AAPL','nvidia':'NVDA','tesla':'TSLA','microsoft':'MSFT','alphabet':'GOOGL','google':'GOOGL',
         'amazon':'AMZN','sp500':'^GSPC','s&p 500':'^GSPC','nasdaq':'^IXIC','dow':'^DJI'}
MARKET_MENU=['Gold (futures)','Silver (futures)','Copper (futures)','Bitcoin','Ethereum','S&P 500','Nasdaq','Nvidia','Apple','Other symbol']
MARKET_SYMBOLS=['GC=F','SI=F','HG=F','BTC-USD','ETH-USD','^GSPC','^IXIC','NVDA','AAPL','']

def symbol_for(query):
    query=query.strip().lower()
    symbol=ALIASES.get(query,query.upper())
    return symbol if re.fullmatch(r'\^?[A-Z0-9][A-Z0-9.=-]{0,15}',symbol) else None

def market_query(query):
    q=re.sub(r'\b(?:stock|stocks|crypto|price|prices|quote|chart|today|current|last 7 days|of|the)\b',' ',query.lower()).strip()
    q=' '.join(q.split())
    if not re.search(r'\b(price|prices|quote|stock|chart)\b',query,re.I):
        return None
    return symbol_for(q) if q in ALIASES or re.fullmatch(r'\^?[A-Z][A-Z0-9.=-]{0,7}',query.split()[0] if query.split() else '') and len(q.split())==1 else None

def market_hint(query):
    """Quote card for exact familiar asset names without suppressing web results."""
    q=query.strip().lower()
    return ALIASES.get(q) or (symbol_for(query) if re.fullmatch(r"[A-Z]{2,6}[-=][A-Z]+|\^[A-Z]{2,8}",query.strip()) else None)

def quote_label(symbol,data):
    if not data:return symbol+" / price chart"
    meta,points=data
    price=meta.get("regularMarketPrice")
    if not isinstance(price,(int,float)) or not math.isfinite(price):price=points[-1][1]
    return f"{symbol} {price:,.2f} {meta.get('currency','')} / price chart"

_cache={}
_locks={}
async def market_data(symbol,period):
    if not symbol_for(symbol) or period not in ('week','day','fortnight','month','halfyear'):
        return None
    key=(symbol,"day" if period=="day" else "long" if period=="halfyear" else "short")
    if key in _cache and time.monotonic()-_cache[key][0]<120:
        return _cache[key][1]
    # One queue for all market requests avoids stampedes and abuse.
    lock=_locks.setdefault('market',asyncio.Lock())
    async with lock:
        if key in _cache and time.monotonic()-_cache[key][0]<120:
            return _cache[key][1]
        try:
            async with web_session() as session:
                # Short ranges use actual intraday observations for the image
                # chart; the text chart can still show daily closes efficiently.
                url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol,safe='')
                params=({'range':'1d','interval':'5m'} if period=='day' else
                        {'range':'6mo','interval':'1d'} if period=='halfyear' else
                        {'range':'1mo','interval':'1h'})
                try:raw,_=await fetch(session,url,params)
                except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):
                    raw,_=await fetch(session,url.replace("query1.finance","query2.finance"),params)
            result=json.loads(raw)['chart']['result'][0]
            meta=dict(result['meta']);meta['nic_interval']=params['interval']; ts=result.get('timestamp',[]); closes=result['indicators']['quote'][0]['close']
            points=[(int(t),float(v)) for t,v in zip(ts,closes) if isinstance(v,(int,float)) and math.isfinite(v)]
            if not points:
                return None
            data=(meta,points)
            if len(_cache)>=128:
                _cache.pop(next(iter(_cache)))
            _cache[key]=(time.monotonic(),data)
            return data
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError,IndexError):
            return None

def time_ticks(first,last,count,period):
    """Evenly spaced time-axis ticks, with real UTC labels."""
    n=max(2,count)
    fmt="%H:%M" if period=="day" else "%d.%m"
    if first==last:return [(0.5,datetime.fromtimestamp(first,timezone.utc).strftime(fmt))]
    return [(i/(n-1),datetime.fromtimestamp(first+(last-first)*i/(n-1),timezone.utc).strftime(fmt)) for i in range(n)]

def observation_ticks(points,count,period):
    """Equally spaced actual observations: no timestamps are interpolated."""
    n=len(points)
    if n==1:return [(0.5,datetime.fromtimestamp(points[0][0],timezone.utc).strftime("%H:%M" if period=="day" else "%d.%m"))]
    indices=sorted(set(round(i*(n-1)/max(1,count-1)) for i in range(count)))
    fmt="%H:%M" if period=="day" else "%d.%m"
    return [(i/(n-1),datetime.fromtimestamp(points[i][0],timezone.utc).strftime(fmt)) for i in indices]

def axis_rows(first,last,plotw,lw,period,ticks=None):
    if ticks is None:ticks=time_ticks(first,last,min(7,max(2,plotw//8)),period)
    axis=["-"]*plotw;labels=[" "]*plotw
    taken=[]
    for frac,label in sorted(ticks,key=lambda x: (x[0] not in (0,1),x[0])):
        x=round(frac*(plotw-1));axis[x]="+" if x else "-"
        start=max(0,min(plotw-len(label),x-len(label)//2))
        if len(label)>plotw or any(start < b+1 and start+len(label)>a-1 for a,b in taken):continue
        labels[start:start+len(label)]=label;taken.append((start,start+len(label)-1))
    return [" "*lw+"+"+"".join(axis)," "*(lw+1)+"".join(labels).rstrip()]

def grid_series(grid,coords,point,stroke):
    def put(x,y,ch):
        old=grid[y][x]
        if old==" " or old in (point,stroke):
            grid[y][x]=ch
        elif old!=ch:grid[y][x]="*"
    for (x0,y0),(x1,y1) in zip(coords,coords[1:]):
        steps=max(abs(x1-x0),abs(y1-y0),1)
        for k in range(1,steps):
            put(round(x0+(x1-x0)*k/steps),round(y0+(y1-y0)*k/steps),stroke)
    for x,y in coords:put(x,y,point)

def chart_lines(meta,points,period,width,height):
    """Low-byte text chart: daily marks and connected segments, labeled axes."""
    width=max(18,width);height=max(3,min(9,height-8))
    points=period_points(meta,points,period)
    if not points:return ["No market observations available."]
    kind=str(meta.get("instrumentType","")).upper();crypto=kind=="CRYPTOCURRENCY"
    currency=str(meta.get("currency",""))[:8];symbol=str(meta.get("symbol",""))[:16]
    label=str(meta.get("shortName") or meta.get("longName") or symbol)
    fmt=lambda x:f"{x:.2f}" if abs(x)>=1 else f"{x:.5g}"
    first,last=points[0][1],points[-1][1]
    lo,hi=min(v for _,v in points),max(v for _,v in points);span=hi-lo
    lw=min(max(len(fmt(lo)),len(fmt(hi)),5),width//2-1)
    plotw=max(3,width-lw-1)
    grid=[[" "]*plotw for _ in range(height)]
    t0,t1=points[0][0],points[-1][0]
    trading_time=is_session_instrument(meta)
    coords=[(round((i/max(1,len(points)-1) if trading_time else (t-t0)/max(1,t1-t0))*(plotw-1)),round((hi-v)*(height-1)/span) if span else height//2) for i,(t,v) in enumerate(points)]
    grid_series(grid,coords,"*",".")
    lines=[f"{symbol} | {label}",{"week":"7 CALENDAR DAYS" if crypto else "LAST 7 TRADING SESSIONS","day":"LATEST DAY / UTC" if crypto else "LATEST SESSION / UTC","fortnight":"LAST 14 CALENDAR DAYS","month":"LAST 28 CALENDAR DAYS","halfyear":"LAST 6 MONTHS"}[period],f"Last {fmt(last)} {currency}"]
    lines.append(f"Period {100*(last/first-1):+.2f}% ({len(points)} pts)" if first else f"{len(points)} observations")
    for y,row in enumerate(grid):
        tick=y in (0,height//2,height-1)
        axis=fmt(hi-span*y/(height-1)) if tick else ""
        lines.append(axis[-lw:].rjust(lw)+("+" if tick else "|")+"".join(row))
    lines.extend(axis_rows(t0,t1,plotw,lw,period,observation_ticks(points,min(7,max(2,plotw//8)),period) if trading_time else None))
    if trading_time:lines.append("Trading-time axis / observed bars only")
    if period!="day" and meta.get("nic_interval")=="1h":lines.append("Last hourly bar per day (not official close)")
    lines.append("Yahoo Finance / may be delayed")
    if kind=="FUTURE":lines.append("Futures contract, not spot price")
    lines.append("UTC "+datetime.fromtimestamp(t1,timezone.utc).strftime("%Y-%m-%d %H:%M"))
    return [x[:width] for x in lines]

def market_symbols(query):
    """Recognize currency and comparison without pretending unlike units align."""
    parts=re.split(r"\s+(?:vs\.?|versus)\s+",query.strip(),flags=re.I)
    if len(parts)>2:return []
    out=[]
    for part in parts:
        m=re.fullmatch(r"(.+?)\s+in\s+(USD|EUR|GBP|JPY|CHF|CAD|AUD)",part,re.I)
        if m:
            base=symbol_for(m[1])
            if not base or not re.fullmatch(r"(BTC|ETH|SOL)-[A-Z]{3}",base):return []
            symbol=base.split("-")[0]+"-"+m[2].upper()
        else:symbol=symbol_for(part)
        if not symbol:return []
        out.append(symbol)
    return list(dict.fromkeys(out))

def period_points(meta,points,period,intraday=False):
    points=sorted(points)
    if not points or period=="day":return points
    daily={datetime.fromtimestamp(t,timezone.utc).date():(t,v) for t,v in points}
    latest=max(daily)
    if period=="week" and meta.get("instrumentType")!="CRYPTOCURRENCY":
        dates=sorted(daily)[-7:]
    elif period=="halfyear":
        from calendar import monthrange
        month=(latest.month-7)%12+1;year=latest.year-(latest.month<=6)
        cutoff=latest.replace(year=year,month=month,day=min(latest.day,monthrange(year,month)[1]))
        dates=[d for d in sorted(daily) if d>=cutoff]
    else:
        cutoff=latest-timedelta(days={"week":6,"fortnight":13,"month":27}[period])
        dates=[d for d in sorted(daily) if d>=cutoff]
    if intraday:
        selected=set(dates)
        return [(t,v) for t,v in points if datetime.fromtimestamp(t,timezone.utc).date() in selected]
    return [daily[d] for d in dates]

def comparison_series(a,b,period,intraday=False):
    # Anchor both series at the first shared time bucket, but retain each
    # instrument's own samples and timestamps. Do not remove weekend crypto
    # observations, synthesize equity values, or move equity times onto BTC.
    aa=period_points(*a,period,intraday=intraday);bb=period_points(*b,period,intraday=intraday)
    if period=="day":key=lambda t:t//300
    elif intraday and period!="halfyear" and a[0].get("nic_interval")=="1h" and b[0].get("nic_interval")=="1h":
        key=lambda t:t//3600
    else:key=lambda t:datetime.fromtimestamp(t,timezone.utc).date()
    ad={key(t):(t,v) for t,v in aa};bd={key(t):(t,v) for t,v in bb}
    common=sorted(ad.keys()&bd.keys())
    if not common:return []
    first=common[0]
    anchors=[ad[first],bd[first]]
    out=[]
    for pts,(start,base) in zip((aa,bb),anchors):
        if not base:return []
        observed=[(t,100*(v/base-1)) for t,v in pts if t>=start]
        if len(observed)<2:return []
        out.append(observed)
    return out

def observation_segments(points,period,meta,intraday=False):
    """Split missing samples, but connect adjacent daily trading closes.

    Daily close charts conventionally join successive sessions. Connect
    ordinary weekends/long holiday weekends for exchange instruments,
    not multi-day outages or missing intraday observations.
    """
    cadence=300 if period=="day" else 3600 if intraday and meta.get("nic_interval")=="1h" else 86400
    # Yahoo observations sometimes shift by 30 minutes at the close or DST.
    # A missing hourly interval or closed day must still make a visible break.
    max_gap=(4*86400+3600 if cadence==86400 and is_session_instrument(meta) else cadence*1.6)
    segments=[]
    for item in points:
        if not segments or item[0]-segments[-1][-1][0]>max_gap:segments.append([])
        segments[-1].append(item)
    return segments

def is_session_instrument(meta):
    return str(meta.get("instrumentType","")).upper() in ("EQUITY","ETF","INDEX","FUTURE","MUTUALFUND","OPTION")

def quote_holds(segments,meta,end):
    """Last observed quote across session gaps; never synthesize trades.

    Extend only session-based instruments, including the final closed interval.
    Crypto interruptions remain actual gaps. A caller must style these as
    stale/held quotes, distinctly from observations.
    """
    if not is_session_instrument(meta):
        return []
    holds=[]
    for left,right in zip(segments,segments[1:]):
        start,value=left[-1]
        if right[0][0]>start:holds.append((start,right[0][0],value))
    if segments:
        start,value=segments[-1][-1]
        if end>start:holds.append((start,end,value))
    return holds

def comparison_lines(a,b,period,width,height):
    series=comparison_series(a,b,period)
    if not series:return ["No overlapping market observations for this period."]
    label=lambda d:d[0].get("symbol","?")
    lw=min(8,width//2-1);plotw=max(3,width-lw-1);h=max(3,min(9,height-8))
    lo=min(v for points in series for _,v in points);hi=max(v for points in series for _,v in points)
    first,last=min(p[0][0] for p in series),max(p[-1][0] for p in series)
    grid=[[" "]*plotw for _ in range(h)]
    def coord(t,v):
        return round((t-first)*(plotw-1)/max(1,last-first)),round((hi-v)*(h-1)/(hi-lo)) if hi!=lo else h//2
    for instrument,points,ch,stroke in zip((a,b),series,"AB",".,"):
        for segment in observation_segments(points,period,instrument[0]):
            grid_series(grid,[coord(t,v) for t,v in segment],ch,stroke)
    for instrument,points,mark in zip((a,b),series,":;"):
        segments=observation_segments(points,period,instrument[0])
        for start,end,value in quote_holds(segments,instrument[0],last):
            x0,y=coord(start,value);x1,_=coord(end,value)
            for x in range(x0+1,x1+1,2):
                if grid[y][x]==" ":grid[y][x]=mark
    left=f"A {label(a)} {series[0][-1][1]:+.2f}%";right=f"B {label(b)} {series[1][-1][1]:+.2f}%"
    lines=[f"{label(a)} vs {label(b)}",f"Change from common start (%) / A:{len(series[0])} B:{len(series[1])} pts"]
    if len(left)+len(right)+2<=width:lines.append(left+" "*(width-len(left)-len(right))+right)
    else:lines.extend([left,right])
    for y,row in enumerate(grid):
        tick=y in (0,h//2,h-1)
        axis=f"{hi-(hi-lo)*y/(h-1):+.2f}" if tick else ""
        lines.append(axis[-lw:].rjust(lw)+("+" if tick else "|")+"".join(row))
    lines.extend(axis_rows(first,last,plotw,lw,period))
    lines.extend(["A . / B , / * overlap. : ; last quote (no data).","Yahoo Finance / UTC / quoted currency changes."])
    return [x[:width] for x in lines]

def observation_lines(data,period,width):
    """Auditable provider values used in the high-resolution plot."""
    lines=["MARKET OBSERVATIONS / Yahoo Finance",
           "UTC timestamps label provider bars.","Dashed holds are not observations.",""]
    if len(data)==1 and is_session_instrument(data[0][0]):lines[2]="Trading time: consecutive observed bars; closed/unobserved time omitted."
    normalized=comparison_series(*data,period,intraday=True) if len(data)==2 else []
    for i,(meta,points) in enumerate(data):
        symbol=str(meta.get("symbol","?"))
        series=dict(normalized[i]) if normalized else {}
        visible=period_points(meta,points,period,intraday=True)
        if normalized:visible=[(t,v) for t,v in visible if t in series]
        lines.extend([f"{symbol} / {meta.get('currency','')} / {meta.get('nic_interval','?')}",
                      "Most recent first."])
        for t,v in reversed(visible):
            stamp=datetime.fromtimestamp(t,timezone.utc).strftime("%d.%m %H:%M")
            change=f" {series[t]:+.2f}%" if t in series else ""
            lines.append(f"{stamp} {v:.6g}{change}")
        lines.extend(["","Historical series:",
                      "https://finance.yahoo.com/quote/"+quote(symbol,safe="")+"/history/",""])
    return lines

def market_picture(data,period,size="full",codec="jpeg",web_hd=False):
    """Antialiased, labeled graph of genuine intraday or daily observations."""
    from PIL import Image,ImageDraw,ImageFont
    from io import BytesIO
    tiny=size=="tiny";huge=size=="huge"
    # Robot36 has a native 320x240 scan. Use it for the full graph rather
    # than upscaling an already tiny 160x120 text-like bitmap.
    w,h=((160,100) if tiny else (320,200)) if codec=="cga" else (160,120) if tiny and codec=="robot24" else (80,60) if tiny else (320,240)
    scale=1 if codec=="cga" else 2;W,H=w*scale,h*scale
    image=Image.new("RGB",(W,H),"#000000" if codec=="cga" else "#101a16");draw=ImageDraw.Draw(image)
    native_cga=codec=="cga"
    if native_cga:draw.fontmode="1"
    def ink(color):return "#ffffff" if native_cga else color
    def gridline(xa,ya,xb,yb):
        if native_cga:
            if ya==yb:
                for x in range(round(xa),round(xb)+1,4):draw.point((x,round(ya)),fill="#ffffff")
            else:
                for y in range(round(ya),round(yb)+1,4):draw.point((round(xa),y),fill="#ffffff")
        else:draw.line((xa,ya,xb,yb),fill="#354b3c",width=scale)
    series=comparison_series(*data,period,intraday=True) if len(data)==2 else [period_points(*data[0],period,intraday=True)]
    if not series or not all(series):return None
    cols=(["#55ffff","#ff55ff"] if len(data)==2 else ["#55ffff"]) if codec=="cga" else (["#21dfff","#ff8638"] if len(data)==2 else ["#7ffb9c"]);xs=[t for pts in series for t,v in pts];ys=[v for pts in series for t,v in pts]
    lo,hi=min(ys),max(ys);first,last=min(xs),max(xs)
    trading_time=len(data)==1 and is_session_instrument(data[0][0])
    axis_positions={t:i/max(1,len(series[0])-1) for i,(t,_) in enumerate(series[0])} if trading_time else {}
    def xf(t):
        return axis_positions[t] if trading_time else (t-first)/max(1,last-first)
    if lo==hi:lo-=max(abs(lo)*.01,.01);hi+=max(abs(hi)*.01,.01)
    font=ImageFont.load_default(size=(10 if w>=300 else 7 if w>=160 else 5)*scale)
    titlefont=ImageFont.load_default(size=(12 if w>=300 else 8 if w>=160 else 6)*scale)
    def tw(text,f=font):return draw.textlength(text,font=f)
    def compact(value):
        if len(data)==2:return f"{value:+.1f}%"
        if abs(value)>=10000:return f"{value/1000:.2f}k"
        if abs(value)>=100:return f"{value:.0f}"
        if abs(value)>=1:return f"{value:.2f}"
        return f"{value:.3g}"
    ny=5 if w>=300 else 3
    ylabels=[compact(hi-(hi-lo)*i/(ny-1)) for i in range(ny)]
    margin=round(max(tw(x) for x in ylabels))+5*scale
    x0=max(15*scale,margin);x1=W-5*scale
    y0=(29 if w>=300 else 21 if w>=160 else 11)*scale
    y1=H-((28 if len(data)==2 else 20) if w>=300 else (23 if len(data)==2 else 13) if w>=160 else 8)*scale
    symbols=[str(x[0].get("symbol","?")) for x in data]
    title=symbols[0] if len(symbols)==1 else " vs ".join(symbols)
    if tw(title,titlefont)>W-6*scale:title=" / ".join(symbols)
    draw.text((3*scale,1*scale),title,font=titlefont,fill=ink("#eaf7ed"))
    if w>=160:
        daily=period=="halfyear"
        holds=any(quote_holds(observation_segments(pts,period,d[0],True),d[0],last) for d,pts in zip(data,series))
        if len(data)==1:
            summary=str(data[0][0].get("currency",""))+" | "+str(len(series[0]))+(" bars / trading time" if trading_time else " daily closes" if daily else " observations")
        else:
            summary="Change (%) | "+("dashed: last quote" if holds else "daily closes" if daily else "actual observations")
        draw.text((3*scale,(15 if w>=300 else 10)*scale),summary,font=font,fill=ink("#add8b5"))
    for i,axis in enumerate(ylabels):
        y=y0+(y1-y0)*i/(ny-1);gridline(x0,y,x1,y)
        draw.line((x0-2*scale,y,x0,y),fill=ink("#95b5a0"),width=scale)
        draw.text((x0-4*scale-tw(axis),max(0,y-(5 if w>=300 else 3)*scale)),axis,font=font,fill=ink("#dbe9df"))
    tick_count=5 if w>=300 else 3 if w>=160 else 2
    ticks=observation_ticks(series[0],tick_count,period) if trading_time else time_ticks(first,last,tick_count,period)
    occupied=[]
    for frac,label in sorted(ticks,key=lambda x:(x[0] not in (0,1),x[0])):
        x=x0+(x1-x0)*frac;gridline(x,y0,x,y1+2*scale)
        L=tw(label);start=max(1*scale,min(W-L-1*scale,x-L/2))
        if all(start>=b+scale or start+L<=a-scale for a,b in occupied):
            draw.text((start,y1+3*scale),label,font=font,fill=ink("#dbe9df"));occupied.append((start,start+L))
    draw.line((x0,y0,x0,y1,x1,y1),fill=ink("#95b5a0"),width=scale)
    # Draw thin dashed holds first, using a distinct style for stale prices.
    # No diagonal interpolation overnight or over the weekend.
    from PIL import ImageColor
    bg=ImageColor.getrgb("#000000" if codec=="cga" else "#101a16")
    held_colors=[]
    for idx,pts in enumerate(series):
        c=ImageColor.getrgb(cols[idx])
        held=c if native_cga else tuple(round(a+(b-a)*.64) for a,b in zip(bg,c))
        held_colors.append(held)
        if len(series)!=2:continue
        segments=observation_segments(pts,period,data[idx][0],intraday=True)
        for start,end,value in quote_holds(segments,data[idx][0],last):
            xa=x0+(x1-x0)*(start-first)/max(1,last-first)
            xb=x0+(x1-x0)*(end-first)/max(1,last-first)
            y=y0+(y1-y0)*(hi-value)/(hi-lo)
            dash=max(2,3*scale if w>=160 else 2*scale)
            for x in range(round(xa),round(xb),dash*2):
                draw.line((x,y,min(x+dash,xb),y),fill=held,width=2*scale if w>=300 else scale)
    for idx,pts in enumerate(series):
        # A single session-based security uses an observation-index axis.
        # Only the actual samples are joined, as on conventional stock charts.
        # Comparisons must retain shared UTC time and explicitly held quotes.
        segments=[pts] if trading_time else observation_segments(pts,period,data[idx][0],intraday=True)
        for seg in segments:
            coords=[(x0+(x1-x0)*xf(t),y0+(y1-y0)*(hi-v)/(hi-lo)) for t,v in seg]
            # Robot36 chroma is sampled per 2x2 block. Saturated 3-4 pixel
            # strokes retain their distinct colours after real PCM decoding.
            stroke=(4 if w>=300 else 3 if w>=160 else 2) if len(series)==2 else (2 if w>=300 else 1)
            if len(coords)>1:draw.line(coords,fill=cols[idx],width=stroke*scale,joint="curve")
            if len(coords)==1 or len(pts)<25:
                r=(2 if len(series)==2 else 1)*scale if w>=160 else 1
                for x,y in coords:draw.ellipse((x-r,y-r,x+r,y+r),fill=cols[idx])
        if len(series)==2 and w>=160:
            txt=symbols[idx]
            ly=H-(13 if w>=300 else 9)*scale
            sw=8*scale
            xx=3*scale if idx==0 else max(3*scale,W-tw(txt)-sw-7*scale)
            draw.rectangle((xx,ly+2*scale,xx+sw,ly+6*scale),fill=cols[idx])
            draw.text((xx+sw+3*scale,ly),txt,font=font,fill=cols[idx])
    if not (web_hd and huge and codec in ("jpeg","webp")):
        # Box-filter supersampling keeps lines antialiased without ringing
        # around flat-color graphic regions, which compress much better.
        image=image.resize((w,h),Image.Resampling.BOX if codec=="webp" else Image.Resampling.LANCZOS)
    limit=48000 # companion frame cap; preserve native graph resolution
    target=5000 if tiny else 12000 if not huge else limit
    if codec=="cga":
        out=BytesIO();image.save(out,format="PNG");return out.getvalue()
    if codec=="webp":
        from webp_codec import encode_webp
        return encode_webp(image,5000 if tiny else 20000 if not huge else 48000,graphics=True)
    # Keep axes and text sharp with an adaptive palette instead of shrinking
    # the plot. A complex graph can exceed the target but not the wire cap.
    from PIL import ImageColor
    # Reserve both trace colours before allocating antialias shades. Median-cut
    # can erase a sparse equity trace when the much longer crypto trace
    # dominates the histogram. This happened on a real BTC/NVDA Robot36 frame.
    base=[ImageColor.getrgb(c) for c in ["#101a16",*cols,"#354b3c","#95b5a0","#eaf7ed","#add8b5","#dbe9df"]]
    colors=list(dict.fromkeys(base+held_colors))
    bg=colors[0]
    for f in (.5,.25,.75,.125,.875,.375,.625):
        for color in base[1:]:
            rgb=tuple(round(a+(b-a)*f) for a,b in zip(bg,color))
            if rgb not in colors:colors.append(rgb)
    for quality in ((75,65,50,40) if codec=="jpeg" else (48,32,16,8)):
        out=BytesIO()
        if codec=="jpeg":image.save(out,format="JPEG",quality=quality,optimize=True)
        else:
            palette=Image.new("P",(1,1))
            chosen=colors[:quality]
            palette.putpalette([v for c in chosen for v in c]+list(bg)*(256-len(chosen)))
            image.quantize(palette=palette,dither=Image.Dither.NONE).save(out,format="PCX" if codec=="pcx" else "GIF")
        payload=out.getvalue()
        if len(payload)<=target:return payload
    return payload if len(payload)<=limit else None

async def internet_archive(query):
    from retrieval import extract_text,parse_wiby
    query=query.strip()
    async with web_session() as session:
        if query.startswith(("http://","https://")):
            validate_url(query)
            raw,_=await fetch(session,"https://archive.org/wayback/available",{"url":query})
            snap=json.loads(raw).get("archived_snapshots",{}).get("closest",{})
            url=snap.get("url","")
            if snap.get("available") and urlsplit(url).hostname=="web.archive.org":
                return [Source("Wayback snapshot "+str(snap.get("timestamp",""))[:8],url,"Archived copy; press Enter for the snapshot link. The archived site may not be readable in text mode.",[("Read capture",url)],kind="archive",opened=True)]
            return []
        raw,_=await fetch(session,"https://archive.org/advancedsearch.php",{"q":"mediatype:texts AND ("+query[:160]+")","fl[]":["identifier","title","creator","year","description"],"rows":"12","output":"json"})
        result=[]
        for item in json.loads(raw).get("response",{}).get("docs",[]):
            ident=str(item.get("identifier",""))
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}",ident):continue
            url="https://archive.org/details/"+ident
            title=str(item.get("title",ident))[:200]
            desc=BeautifulSoup(str(item.get("description","")),"html.parser").get_text(" ",strip=True)
            result.append(Source(title,url,("Creator: "+str(item.get("creator",""))+" / "+str(item.get("year",""))+"\n\n"+desc)[:3000],[("Archive item / available formats",url),("Try OCR text file",":ia-text "+ident)],kind="archive",opened=True))
        return result

async def archive_text(ident):
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}",ident):return []
    async with web_session() as session:
        raw,_=await fetch(session,"https://archive.org/metadata/"+ident)
        data=json.loads(raw)
        if data.get("is_dark") or data.get("metadata",{}).get("access-restricted-item")=="true":return []
        candidates=[x for x in data.get("files",[]) if x.get("format")=="DjVuTXT" and x.get("private")!="true"]
        if not candidates:return []
        name=candidates[0].get("name","")
        if not name or "/" in name:return []
        url="https://archive.org/download/"+ident+"/"+quote(name,safe="")
        raw,final=await fetch(session,url)
        return [Source(str(data.get("metadata",{}).get("title",ident))[:200],final,"Public OCR text (first 100,000 characters; recognition errors possible).\n\n"+raw[:100000],kind="archive",opened=True)]

async def wiby_search(query):
    from retrieval import parse_wiby
    async with web_session() as session:
        raw,_=await fetch(session,"https://wiby.me/json/",{"q":query[:200]})
    return parse_wiby(raw)

async def space_alerts():
    async with web_session() as session:
        raw,_=await fetch(session,"https://services.swpc.noaa.gov/products/alerts.json")
    out=[]
    for alert in json.loads(raw)[:15]:
        msg=alert.get("message","")
        if msg:out.append(Source("SWPC | "+str(alert.get("issue_datetime",""))[:23]+" UTC","https://www.spaceweather.gov/products/alerts-watches-and-warnings",msg[:5000],kind="feed",opened=True))
    return out

async def cloudflare_incidents():
    """Official service status API, distinct from Radar's global outages."""
    url="https://www.cloudflarestatus.com/api/v2/incidents.json"
    try:
        async with web_session() as session:raw,_=await fetch(session,url)
        result=[]
        for item in json.loads(raw).get("incidents",[])[:20]:
            link=item.get("shortlink","")
            try:validate_url(link)
            except (ValueError,TypeError):continue
            details=["Status: "+str(item.get("status","unknown")),
                     "Impact: "+str(item.get("impact","unknown"))]
            for update in item.get("incident_updates",[])[:8]:
                text=str(update.get("body",""))[:1800]
                stamp=str(update.get("created_at",""))
                details.extend(["",stamp,str(update.get("status","")),text])
            result.append(Source(str(item.get("name","Service incident"))[:160],link,"\n".join(details),[("Official incident",link)],published=str(item.get("created_at","")),publisher="Cloudflare Status",kind="feed",opened=True))
        return result or [Source("Cloudflare Status","https://www.cloudflarestatus.com/","No recent incident records returned.",kind="feed",opened=True)]
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError):return []

async def network_outages():
    """Optional authenticated Radar API, otherwise public IODA signals."""
    import os
    token=os.environ.get("CLOUDFLARE_RADAR_TOKEN","")
    if token:
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=7),trust_env=False) as session:
                async with session.get("https://api.cloudflare.com/client/v4/radar/annotations/outages",
                    params={"limit":20,"dateRange":"7d","format":"json"},headers={"Authorization":"Bearer "+token},allow_redirects=False) as response:
                    response.raise_for_status()
                    payload=bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        payload.extend(chunk)
                        if len(payload)>512*1024:raise ValueError("Radar response too large")
            data=json.loads(payload)
            if data.get("success"):
                out=[]
                for x in data.get("result",{}).get("annotations",[])[:20]:
                    area=str(x.get("scope") or ", ".join(map(str,x.get("locations") or [])) or "Unknown area")
                    info=x.get("outage") or {};start=str(x.get("startDate",""));end=x.get("endDate")
                    text="Start UTC: "+start+"\nEnd UTC: "+str(end or "not reported")+"\nType: "+str(info.get("outageType") or x.get("eventType","unknown"))+"\nCause: "+str(info.get("outageCause") or "not reported")+"\n"+str(x.get("description") or "")
                    links=[];url=x.get("linkedUrl") or ""
                    try:validate_url(url);links=[("Radar linked report",url)]
                    except (ValueError,TypeError):pass
                    out.append(Source("Radar / "+area,"https://radar.cloudflare.com/outage-center",text,links,published=start,publisher="Cloudflare Radar",kind="feed",opened=True))
                return out or [Source("Cloudflare Radar / no listed outages","https://radar.cloudflare.com/outage-center","The last seven-day query returned no outage annotations. This is not proof every connection is working.",kind="feed",opened=True)]
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError):pass
    now=int(time.time())
    try:
        async with web_session() as session:
            raw,_=await fetch(session,"https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events",{"from":now-24*3600,"until":now,"limit":100})
        records=json.loads(raw).get("data") or []
        records=[x for x in records if isinstance(x,dict) and isinstance(x.get("start"),int) and x["start"]+max(0,x.get("duration") or 0)>=now-24*3600]
        records.sort(key=lambda x:x["start"],reverse=True)
        out=[]
        for x in records[:20]:
            start=datetime.fromtimestamp(x["start"],timezone.utc).isoformat()
            url="https://ioda.inetintel.cc.gatech.edu/"
            # IODA events are measurement signals, not necessarily independently confirmed outages.
            text="Network: "+str(x.get("location_name") or x.get("location","unknown"))+"\nData source: "+str(x.get("datasource","unknown"))+"\nStart UTC: "+start+"\nMeasured duration: "+str(x.get("duration","unknown"))+" s\nAutomated Internet disruption signal; cause and extent are not independently confirmed."
            out.append(Source("IODA / "+str(x.get("location_name") or x.get("location","unknown"))[:130],url,text,published=start,publisher="Georgia Tech IODA",kind="feed",opened=True))
        if out:return out
        return [Source("IODA / no new signals in returned sample","https://ioda.inetintel.cc.gatech.edu/","The bounded query did not return an overlapping event for the last 24 hours. Cloudflare service incidents are a separate feed.",[("Cloudflare service incidents",":incidents")],kind="feed",opened=True)]
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError):return await cloudflare_incidents()

async def disaster_updates():
    """ReliefWeb needs an approved appname. Always offer a working native fallback."""
    import os
    from knowledge import read_feed,feed_text
    appname=os.environ.get("RELIEFWEB_APPNAME","")
    if appname:
        try:
            async with web_session() as session:
                raw,_=await fetch(session,"https://api.reliefweb.int/v2/reports",{"appname":appname,"limit":"15","sort[]":"date.created:desc",
                  "fields[include][]":["title","url","url_alias","date","body","source"]})
            out=[]
            for row in json.loads(raw).get("data",[])[:15]:
                x=row.get("fields") or {};url=x.get("url_alias") or x.get("url","")
                try:validate_url(url)
                except (ValueError,TypeError):continue
                body=BeautifulSoup(str(x.get("body") or ""),"html.parser").get_text("\n",strip=True)
                date=x.get("date") or {}
                out.append(Source(str(x.get("title","Report"))[:250],url,body[:18000] or "ReliefWeb report record.",[("ReliefWeb report",url)],published=str(date.get("original") or date.get("created") or ""),publisher="ReliefWeb",kind="feed",opened=True))
            if out:return out
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError):pass
    items=await read_feed("https://www.gdacs.org/xml/rss.xml")
    # GDACS is a different dataset; never call these ReliefWeb reports.
    for item in items:item.publisher="GDACS"
    return [feed_text(x) if x.feed_body else x for x in items[:25]]


async def solar_status():
    """Current GOES flare and planetary Kp reports, independent of AI."""
    async with web_session() as session:
        async def read(url):
            try:return json.loads((await fetch(session,url))[0])
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):return []
        kp,flare,history=await asyncio.gather(read("https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"),read("https://services.swpc.noaa.gov/json/goes/primary/xray-flares-latest.json"),read("https://services.swpc.noaa.gov/json/goes/primary/xray-flares-7-day.json"))
    from observatory import SOLAR_IMAGES
    out=[]
    if kp and isinstance(kp[-1],list) and len(kp[-1])>=2:
        kp=[{"time_tag":kp[-1][0],"Kp":kp[-1][1]}]
    if kp and isinstance(kp[-1],dict):
        last=kp[-1]
        out.append(Source("Geomagnetic activity / planetary Kp","https://www.swpc.noaa.gov/products/planetary-k-index","Kp: "+str(last.get("Kp","unknown"))+" / 9\nObservation UTC: "+str(last.get("time_tag",""))+"\nGlobal index; not a local aurora visibility prediction.",[("NOAA aurora forecast","https://www.swpc.noaa.gov/products/aurora-30-minute-forecast"),("AuroraWatch UK",":aurora")],published=str(last.get("time_tag","")),kind="feed",opened=True))
    if flare and isinstance(flare[-1],dict):
        last=flare[-1]
        body="Current X-ray class: "+str(last.get("current_class","unknown"))+"\nLatest detected flare peak: "+str(last.get("max_class","unknown"))+" at "+str(last.get("max_time",""))+"\n\nRecent recorded flare peaks (UTC):\n"
        body+="\n".join(str(x.get("max_time",""))+"  "+str(x.get("max_class","unknown")) for x in history[-15:] if isinstance(x,dict))
        out.append(Source("Solar X-rays / GOES", "https://www.swpc.noaa.gov/products/goes-x-ray-flux",body,published=str(last.get("time_tag","")),kind="feed",opened=True,images=list(SOLAR_IMAGES)))
    out.append(Source("Solar disk / current observatory images", "https://umbra.gsfc.nasa.gov/images/latest.html",
        "Latest available NASA SDO and NOAA GOES SUVI images. Press i to select a wavelength or the visible solar disk. Individual image observation times may differ from the X-ray flare records. Images are not a prediction or confirmation of a flare.",
        [("NASA current solar images","https://umbra.gsfc.nasa.gov/images/latest.html"),("NOAA solar imagery","https://www.swpc.noaa.gov/products/solar-ultraviolet-imager-suvi")],kind="web",opened=True,images=list(SOLAR_IMAGES)))
    return out

async def aurora_watch():
    url="https://aurorawatch-api.lancs.ac.uk/0.2/status/current-status.xml"
    try:
        async with web_session() as session:raw,_=await fetch(session,url)
        # Strip the fixed external DTD; XML entities are not needed.
        raw=re.sub(r"<!DOCTYPE[^>]*>","",raw)
        if "<!ENTITY" in raw:return []
        root=ET.fromstring(raw);node=root.find("site_status")
        status=node.get("status_id","unknown") if node is not None else "unknown"
        date=root.findtext("updated/datetime","")
        meanings={"green":"No significant activity","yellow":"Minor geomagnetic activity","amber":"Possible aurora","red":"Aurora likely in the UK"}
        return [Source("AuroraWatch UK / current alert","https://aurorawatch.lancs.ac.uk/alerts/",status.upper()+" - "+meanings.get(status,"Status unknown")+"\n\nUK-specific alert; local conditions matter. Data provided by Lancaster University, UK, using the SAMNET and/or AuroraWatchNet magnetometer networks.",published=date,kind="feed",opened=True)]
    except (aiohttp.ClientError,asyncio.TimeoutError,ET.ParseError,ValueError):return []

COMIC_FEED="https://www.smbc-comics.com/comic/rss"
COMIC_FEEDS={
    "smbc":("SMBC",COMIC_FEED),
    "qwantz":("Dinosaur Comics","https://qwantz.com/rssfeed.php"),
    "commitstrip":("CommitStrip","https://www.commitstrip.com/en/feed/"),
    "exocomics":("Extra Ordinary","https://www.exocomics.com/index.xml"),
    "bugmartini":("Bug Martini","https://www.bugmartini.com/feed/"),
}
_comic_cache={}
def comic_key(query):
    q=query.strip().lower()
    return {"qwatz":"qwantz","dinosaur":"qwantz","dinosaur comics":"qwantz","extra ordinary":"exocomics","smbc latest":"smbc"}.get(q,q)

async def comic_search(query):
    # Curated public comic archives, with the publisher's own images.
    query=comic_key(query)
    if query in COMIC_FEEDS:
        from knowledge import read_feed
        name,feed=COMIC_FEEDS[query]
        cached=_comic_cache.get(query)
        if cached and time.monotonic()-cached[0]<600:return cached[1]
        items=await read_feed(feed)
        out=[]
        for item in items:
            if not item.images:continue
            item.kind="comic";item.opened=True;item.snippet_only=False
            if query=="qwantz":
                def secure(url):
                    p=urlsplit(url)
                    return "https://"+url[7:] if p.scheme=="http" and p.hostname in ("www.qwantz.com","qwantz.com") else url
                item.url=secure(item.url)
                item.images=[(label,secure(url)) for label,url in item.images]
            item.text=(item.feed_body or item.text or "Comic image from the publisher feed.")+"\n\n"+name+" / press i for the comic."
            out.append(item)
        if len(_comic_cache)>=48:_comic_cache.pop(next(iter(_comic_cache)))
        _comic_cache[query]=(time.monotonic(),out)
        return out
    if query and not query.isdigit() and query not in ("xkcd","latest"):return []
    number=int(query) if query.isdigit() and len(query)<=6 else 0
    if number==404:number=403
    key=number
    cached=_comic_cache.get(key)
    if cached and time.monotonic()-cached[0]<600:return cached[1]
    async with web_session() as session:
        url="https://xkcd.com/"+(str(number)+"/" if number>0 else "")+"info.0.json"
        raw,_=await fetch(session,url)
    item=json.loads(raw);img=item.get("img","");validate_url(img)
    title=str(item.get("safe_title") or item.get("title","Comic"))
    num=int(item.get("num",0));alt=str(item.get("alt",""))[:1000]
    transcript=str(item.get("transcript") or "").strip()[:3500]
    body="xkcd #"+str(num)+"\n\n"+alt
    if transcript:body+="\n\nTranscript:\n"+transcript
    out=[Source("xkcd / "+title,"https://xkcd.com/"+str(num)+"/",body,kind="comic",opened=True,images=[(title,img)])]
    if len(_comic_cache)>=48:_comic_cache.pop(next(iter(_comic_cache)))
    _comic_cache[key]=(time.monotonic(),out)
    return out
