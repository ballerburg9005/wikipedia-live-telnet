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
    fmt="%H:%M" if period=="day" else "%m-%d"
    if first==last:return [(0.5,datetime.fromtimestamp(first,timezone.utc).strftime(fmt))]
    return [(i/(n-1),datetime.fromtimestamp(first+(last-first)*i/(n-1),timezone.utc).strftime(fmt)) for i in range(n)]

def axis_rows(first,last,plotw,lw,period):
    ticks=time_ticks(first,last,min(7,max(2,plotw//8)),period)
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
    coords=[(round((t-t0)*(plotw-1)/max(1,t1-t0)),round((hi-v)*(height-1)/span) if span else height//2) for t,v in points]
    grid_series(grid,coords,"*",".")
    lines=[f"{symbol} | {label}",{"week":"7 CALENDAR DAYS" if crypto else "LAST 7 TRADING SESSIONS","day":"LATEST DAY / UTC" if crypto else "LATEST SESSION / UTC","fortnight":"LAST 14 CALENDAR DAYS","month":"LAST 28 CALENDAR DAYS","halfyear":"LAST 6 MONTHS"}[period],f"Last {fmt(last)} {currency}"]
    lines.append(f"Period {100*(last/first-1):+.2f}% ({len(points)} pts)" if first else f"{len(points)} observations")
    for y,row in enumerate(grid):
        tick=y in (0,height//2,height-1)
        axis=fmt(hi-span*y/(height-1)) if tick else ""
        lines.append(axis[-lw:].rjust(lw)+("+" if tick else "|")+"".join(row))
    lines.extend(axis_rows(t0,t1,plotw,lw,period))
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
    # Compare only the shared timeline. No extrapolation across holidays
    # or dissimilar trading sessions. HQ plots use actual shared hours.
    aa=period_points(*a,period,intraday=intraday);bb=period_points(*b,period,intraday=intraday)
    if period=="day":key=lambda t:t//300
    elif intraday and period!="halfyear" and a[0].get("nic_interval")=="1h" and b[0].get("nic_interval")=="1h":
        key=lambda t:t//3600
    else:key=lambda t:datetime.fromtimestamp(t,timezone.utc).date()
    ad={key(t):(t,v) for t,v in aa};bd={key(t):(t,v) for t,v in bb}
    common=sorted(ad.keys()&bd.keys())
    if len(common)<2 or not ad[common[0]][1] or not bd[common[0]][1]:return []
    return [[(ad[k][0],100*(d[k][1]/d[common[0]][1]-1)) for k in common] for d in (ad,bd)]

def comparison_lines(a,b,period,width,height):
    series=comparison_series(a,b,period)
    if not series:return ["No overlapping market observations for this period."]
    label=lambda d:d[0].get("symbol","?")
    lw=min(8,width//2-1);plotw=max(3,width-lw-1);h=max(3,min(9,height-8))
    lo=min(v for points in series for _,v in points);hi=max(v for points in series for _,v in points)
    first,last=series[0][0][0],series[0][-1][0]
    grid=[[" "]*plotw for _ in range(h)]
    for points,ch,stroke in zip(series,"AB",".,"):
        coords=[(round((t-first)*(plotw-1)/max(1,last-first)),round((hi-v)*(h-1)/(hi-lo)) if hi!=lo else h//2) for t,v in points]
        grid_series(grid,coords,ch,stroke)
    left=f"A {label(a)} {series[0][-1][1]:+.2f}%";right=f"B {label(b)} {series[1][-1][1]:+.2f}%"
    lines=[f"{label(a)} vs {label(b)}",f"Change from common start (%) / {len(series[0])} pts"]
    if len(left)+len(right)+2<=width:lines.append(left+" "*(width-len(left)-len(right))+right)
    else:lines.extend([left,right])
    for y,row in enumerate(grid):
        tick=y in (0,h//2,h-1)
        axis=f"{hi-(hi-lo)*y/(h-1):+.2f}" if tick else ""
        lines.append(axis[-lw:].rjust(lw)+("+" if tick else "|")+"".join(row))
    lines.extend(axis_rows(first,last,plotw,lw,period))
    lines.extend(["A . / B , / * overlap. Yahoo Finance","Quoted currency change; may be delayed."])
    return [x[:width] for x in lines]

def market_picture(data,period,size="full",codec="jpeg"):
    """Antialiased, labeled graph of genuine intraday or daily observations."""
    from PIL import Image,ImageDraw,ImageFont
    from io import BytesIO
    tiny=size=="tiny";huge=size=="huge"
    # Robot36 has a native 320x240 scan. Use it for the full graph rather
    # than upscaling an already tiny 160x120 text-like bitmap.
    w,h=(160,120) if tiny and codec=="robot24" else (80,60) if tiny else (320,240)
    scale=2;W,H=w*scale,h*scale
    image=Image.new("RGB",(W,H),"#101a16");draw=ImageDraw.Draw(image)
    series=comparison_series(*data,period,intraday=True) if len(data)==2 else [period_points(*data[0],period,intraday=True)]
    if not series or not all(series):return None
    cols=["#7ffb9c","#ffc969"];xs=[t for pts in series for t,v in pts];ys=[v for pts in series for t,v in pts]
    lo,hi=min(ys),max(ys);first,last=min(xs),max(xs)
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
    draw.text((3*scale,1*scale),title,font=titlefont,fill="#eaf7ed")
    if w>=160:
        summary=(str(data[0][0].get("currency",""))+" | "+str(len(series[0]))+" observations") if len(data)==1 else "Change (%) | shared observations"
        draw.text((3*scale,(15 if w>=300 else 10)*scale),summary,font=font,fill="#add8b5")
    for i,axis in enumerate(ylabels):
        y=y0+(y1-y0)*i/(ny-1);draw.line((x0,y,x1,y),fill="#354b3c",width=scale)
        draw.line((x0-2*scale,y,x0,y),fill="#95b5a0",width=scale)
        draw.text((x0-4*scale-tw(axis),max(0,y-(5 if w>=300 else 3)*scale)),axis,font=font,fill="#dbe9df")
    ticks=time_ticks(first,last,5 if w>=300 else 3 if w>=160 else 2,period)
    occupied=[]
    for frac,label in sorted(ticks,key=lambda x:(x[0] not in (0,1),x[0])):
        x=x0+(x1-x0)*frac;draw.line((x,y0,x,y1+2*scale),fill="#354b3c",width=scale)
        L=tw(label);start=max(1*scale,min(W-L-1*scale,x-L/2))
        if all(start>=b+scale or start+L<=a-scale for a,b in occupied):
            draw.text((start,y1+3*scale),label,font=font,fill="#dbe9df");occupied.append((start,start+L))
    draw.line((x0,y0,x0,y1,x1,y1),fill="#95b5a0",width=scale)
    for idx,pts in enumerate(series):
        coords=[(x0+(x1-x0)*(t-first)/max(1,last-first),y0+(y1-y0)*(hi-v)/(hi-lo)) for t,v in pts]
        if len(coords)>1:draw.line(coords,fill=cols[idx],width=(2 if w>=300 else 1)*scale,joint="curve")
        if len(coords)<25:
            r=scale if w>=160 else 1
            for x,y in coords:draw.ellipse((x-r,y-r,x+r,y+r),fill=cols[idx])
        if len(series)==2 and w>=160:
            txt=symbols[idx]
            xx=3*scale if idx==0 else max(3*scale,W-tw(txt)-3*scale)
            draw.text((xx,H-(13 if w>=300 else 9)*scale),txt,font=font,fill=cols[idx])
    image=image.resize((w,h),Image.Resampling.LANCZOS)
    limit=48000 # companion frame cap; preserve native graph resolution
    target=5000 if tiny else 12000 if not huge else limit
    # Keep axes and text sharp with an adaptive palette instead of shrinking
    # the plot. A complex graph can exceed the target but not the wire cap.
    for quality in ((75,65,50,40) if codec=="jpeg" else (48,32,16,8)):
        out=BytesIO()
        if codec=="jpeg":image.save(out,format="JPEG",quality=quality,optimize=True)
        else:image.quantize(colors=quality).save(out,format="PCX" if codec=="pcx" else "GIF")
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

async def solar_status():
    """Current GOES flare and planetary Kp reports, independent of AI."""
    async with web_session() as session:
        async def read(url):
            try:return json.loads((await fetch(session,url))[0])
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):return []
        kp,flare,history=await asyncio.gather(read("https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"),read("https://services.swpc.noaa.gov/json/goes/primary/xray-flares-latest.json"),read("https://services.swpc.noaa.gov/json/goes/primary/xray-flares-7-day.json"))
    out=[]
    if kp and isinstance(kp[-1],dict):
        last=kp[-1]
        out.append(Source("Geomagnetic activity / planetary Kp","https://www.swpc.noaa.gov/products/planetary-k-index","Kp: "+str(last.get("Kp","unknown"))+" / 9\nObservation UTC: "+str(last.get("time_tag",""))+"\nGlobal index; not a local aurora visibility prediction.",published=str(last.get("time_tag","")),kind="feed",opened=True))
    if flare and isinstance(flare[-1],dict):
        last=flare[-1]
        body="Current X-ray class: "+str(last.get("current_class","unknown"))+"\nLatest detected flare peak: "+str(last.get("max_class","unknown"))+" at "+str(last.get("max_time",""))+"\n\nRecent recorded flare peaks (UTC):\n"
        body+="\n".join(str(x.get("max_time",""))+"  "+str(x.get("max_class","unknown")) for x in history[-15:] if isinstance(x,dict))
        out.append(Source("Solar X-rays / GOES", "https://www.swpc.noaa.gov/products/goes-x-ray-flux",body,published=str(last.get("time_tag","")),kind="feed",opened=True))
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
_comic_cache={}
async def comic_search(query):
    # Curated public comic archive. Fetch only the requested published comic.
    query=query.strip().lower()
    if query in ("smbc","smbc latest"):
        from knowledge import read_feed
        items=await read_feed(COMIC_FEED)
        for item in items:
            item.kind="comic";item.opened=True;item.snippet_only=False
            item.text=(item.feed_body or item.text or "Comic image from the publisher feed.")+"\n\nSMBC / press i for the comic."
        return items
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
