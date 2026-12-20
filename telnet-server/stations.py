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
    key=(symbol,"day" if period=="day" else "history")
    if key in _cache and time.monotonic()-_cache[key][0]<120:
        return _cache[key][1]
    # One queue for all market requests avoids stampedes and abuse.
    lock=_locks.setdefault('market',asyncio.Lock())
    async with lock:
        if key in _cache and time.monotonic()-_cache[key][0]<120:
            return _cache[key][1]
        try:
            async with web_session() as session:
                # Request sufficient daily history for seven trading sessions,
                # even across weekends and holidays.
                url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol,safe='')
                raw,_=await fetch(session,url,{'range':'6mo' if period!='day' else '1d','interval':'1d' if period!='day' else '30m'})
            result=json.loads(raw)['chart']['result'][0]
            meta=result['meta']; ts=result.get('timestamp',[]); closes=result['indicators']['quote'][0]['close']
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

def chart_lines(meta,points,period,width,height):
    """ASCII only, actual data points on a compact range-scaled chart."""
    width=max(18,width); height=max(3,min(9,height-8))
    points=sorted(points)
    if not points:
        return ["No market observations available."]
    kind=str(meta.get('instrumentType','')).upper()
    crypto=kind=='CRYPTOCURRENCY'
    if period!='day':
        # Daily observations are distinct UTC dates. Stocks/futures use the
        # last seven available sessions; crypto uses seven consecutive dates.
        by_date={datetime.fromtimestamp(t,timezone.utc).date():(t,v) for t,v in points}
        if period=="week" and not crypto:
            points=[by_date[d] for d in sorted(by_date)[-7:]]
        else:
            latest=max(by_date)
            if period=="halfyear":
                from calendar import monthrange
                month=(latest.month-7)%12+1
                year=latest.year-(latest.month<=6)
                cutoff=latest.replace(year=year,month=month,day=min(latest.day,monthrange(year,month)[1]))
            else:
                cutoff=latest-timedelta(days={"week":6,"fortnight":13,"month":27}[period])
            points=[by_date[d] for d in sorted(by_date) if d>=cutoff]
    currency=str(meta.get('currency',''))[:8]
    symbol=str(meta.get('symbol',''))[:16]
    label=str(meta.get('shortName') or meta.get('longName') or symbol)
    fmt=lambda x: f'{x:.2f}' if abs(x)>=1 else f'{x:.5g}'
    first,last=points[0][1],points[-1][1]
    lo,hi=min(v for _,v in points),max(v for _,v in points)
    span=hi-lo
    # Scale labels at both extremes; reserve the remaining columns for plot.
    lw=min(max(len(fmt(lo)),len(fmt(hi)),5),width//2-1)
    plotw=max(3,width-lw-2)
    grid=[[' ']*plotw for _ in range(height)]
    coordinates=[]
    for t,v in points:
        x=round((t-points[0][0])*(plotw-1)/max(1,points[-1][0]-points[0][0])); y=round((hi-v)*(height-1)/span) if span else height//2
        coordinates.append((x,y))
    # Join actual observations with dotted guide segments; * marks data.
    for (x0,y0),(x1,y1) in zip(coordinates,coordinates[1:]):
        steps=max(abs(x1-x0),abs(y1-y0),1)
        for k in range(1,steps):
            x=round(x0+(x1-x0)*k/steps);y=round(y0+(y1-y0)*k/steps)
            grid[y][x]='.'
    for x,y in coordinates: grid[y][x]='*'
    lines=[f'{symbol} | {label}'[:width],({'week': '7 CALENDAR DAYS' if crypto else 'LAST 7 TRADING SESSIONS','day':'LATEST DAY / UTC' if crypto else 'LATEST SESSION / UTC','fortnight':'LAST 14 CALENDAR DAYS','month':'LAST 28 CALENDAR DAYS','halfyear':'LAST 6 MONTHS'}[period]),f'Last {fmt(last)} {currency}'[:width]]
    if first:
        lines.append(f'Period {100*(last/first-1):+.2f}% ({len(points)} pts)'[:width])
    else:
        lines.append(f'{len(points)} observations')
    for i,row in enumerate(grid):
        axis=fmt(hi) if i==0 else fmt(lo) if i==height-1 else ''
        lines.append(axis[-lw:].rjust(lw)+'|'+''.join(row))
    lines.append(' '*lw+'+'+'-'*plotw)
    fmtdate='%m-%d' if period!='day' else '%H:%M'
    a=datetime.fromtimestamp(points[0][0],timezone.utc).strftime(fmtdate); b=datetime.fromtimestamp(points[-1][0],timezone.utc).strftime(fmtdate)
    lines.append((a+' '*max(1,width-len(a)-len(b))+b)[:width])
    lines.append('Yahoo Finance / may be delayed')
    if kind=='FUTURE': lines.append('Futures contract, not spot price')
    lines.append('UTC '+datetime.fromtimestamp(points[-1][0],timezone.utc).strftime('%Y-%m-%d %H:%M'))
    return [x[:width] for x in lines]
