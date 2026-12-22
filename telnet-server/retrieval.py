"""Read-only public web retrieval with strict limits and SSRF protection."""
import asyncio
import ipaddress
import base64
import json
import re
import socket
import xml.etree.ElementTree as ET
from xml.parsers import expat
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urljoin, urlsplit, unquote
import aiohttp
from bs4 import BeautifulSoup

UA = "wikipedia-live-telnet/2 (https://github.com/ballerburg9005/wikipedia-live-telnet)"
MAX_BYTES = 512 * 1024
MAX_RESULTS = 16
MAX_CANDIDATES = 32
TARGET_RESULTS = 12
MAX_OPEN_CANDIDATES = 24
_public_wikis = {}

@dataclass
class Source:
    title: str
    url: str
    text: str
    links: list = field(default_factory=list)
    published: str = ""
    snippet_only: bool = False
    publisher: str = ""
    publisher_url: str = ""
    kind: str = "web"
    feed_body: str = ""
    opened: bool = False
    images: list = field(default_factory=list)
    priority: int = 0
    related_query: str = ""

def public_ip(address):
    try:
        ip = ipaddress.ip_address(address)
        # Mapped addresses must pass the underlying IPv4 policy.
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return ip.is_global and not ip.is_multicast and not ip.is_reserved
    except ValueError:
        return False

def validate_url(url):
    # urlsplit silently removes some raw control characters. Reject them
    # before parsing, rather than passing an ambiguous URL to the client.
    if not isinstance(url,str) or any(ord(c)<=0x20 or ord(c)==0x7f for c in url) or "\\" in url:
        raise ValueError("Invalid whitespace or control characters in URL")
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only public HTTP(S) URLs are permitted")
    if parsed.port not in (None, 80, 443):
        raise ValueError("Only standard web ports are permitted")
    host = parsed.hostname.rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or host.lower().endswith((".local", ".localhost", ".internal")):
            raise ValueError("Non-public hostname")
    else:
        if not public_ip(host):
            raise ValueError("Non-public address")
    return url

class PublicResolver(aiohttp.abc.AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        # Return only checked addresses to the actual connector, not a separate
        # DNS preflight (which would be subject to DNS rebinding).
        records = await asyncio.get_running_loop().getaddrinfo(host, port, family=family, type=socket.SOCK_STREAM)
        if not records or any(not public_ip(record[4][0]) for record in records):
            raise OSError("Non-public DNS answer")
        return [{"hostname": host, "host": addr[0], "port": port, "family": fam,
                 "proto": proto, "flags": socket.AI_NUMERICHOST} for fam, _, proto, _, addr in records]

    async def close(self):
        pass

def web_session():
    connector = aiohttp.TCPConnector(resolver=PublicResolver(), use_dns_cache=False, limit=8)
    return aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=7),
                                 headers={"User-Agent": "Mozilla/5.0 (compatible; " + UA + ")", "Accept-Encoding": "identity", "Accept-Language": "en-US,en;q=0.8"}, trust_env=False, cookie_jar=aiohttp.DummyCookieJar())

async def fetch(session, url, params=None):
    for _ in range(4):
        validate_url(url)
        async with session.get(url, params=params, allow_redirects=False) as response:
            params = None
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(str(response.url), response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            if response.content_type not in ("text/html", "text/plain", "application/xhtml+xml", "application/json", "application/rss+xml", "application/atom+xml", "application/rdf+xml", "application/feed+json", "text/rss+xml", "application/xml", "text/xml"):
                raise ValueError("Unsupported content type")
            data = bytearray()
            async for chunk in response.content.iter_chunked(8192):
                data.extend(chunk)
                if len(data) >= MAX_BYTES:
                    break
            return data[:MAX_BYTES].decode(response.charset or "utf-8", "replace"), str(response.url)
    raise ValueError("Too many redirects")

def extract_text(html, query="", max_chars=4000):
    # Old sites sometimes ship HTML escaped as text or with a stray opening tag.
    if re.search(r"&lt;(?:html|body|table|div|p)\b",html,re.I):
        html=unescape(html)
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    # Many publisher sites put text in a semantic article-body div while
    # their article/main element contains only title, share buttons or promos.
    marked=soup.select('[itemprop="articleBody"], .article-body, .article-content, .story-body, .entry-content, .post-content')
    body=max(marked,key=lambda el:len(el.get_text(" ",strip=True)),default=None)
    if body is None or len(body.get_text(" ",strip=True))<200:
        body=soup.find("article") or soup.find("main") or soup
    for tag in body.select('.social-share, .share-buttons, .advertisement, .related-articles, .newsletter-signup'):
        tag.decompose()
    paragraphs=[re.sub(r"\s+"," ",p.get_text(" ",strip=True)) for p in body.find_all(["p","h1","h2","h3","li"])]
    paragraphs=[p for p in paragraphs if len(p)>20 and not re.match(r"^(Share Icon|Share on |Copy Link|Subscribe to|Set .+ as your preferred source)",p,re.I)]
    # Some publishers use <br> or plain text nodes instead of paragraphs.
    flat=re.sub(r"\s+"," ",body.get_text(" ",strip=True))
    if marked and sum(map(len,paragraphs))<len(flat)//3 and len(flat)>300:
        paragraphs=[re.sub(r"\s+"," ",part).strip() for part in body.get_text("\n",strip=True).splitlines() if len(part.strip())>20]
        if sum(map(len,paragraphs))<len(flat)//3:
            paragraphs=[flat]
    terms = set(re.findall(r"\w{3,}", query.lower()))
    if terms:
        # Select relevant paragraphs, then restore original document order.
        best = sorted(range(len(paragraphs)), key=lambda i: (-len(terms & set(re.findall(r"\w+", paragraphs[i].lower()))), i))[:12]
        paragraphs = [paragraphs[i] for i in sorted(best)]
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    result="\n".join(paragraphs) or body.get_text(" ", strip=True)
    if re.search(r"<(?:body|table|div|span|font|p|img|a|html|tr|td)\b[^>]*>",result,re.I):
        result=BeautifulSoup(unescape(result),"html.parser").get_text(" ",strip=True)
    return title[:300],result[:max_chars]

def normalize_publication_value(value):
    if not isinstance(value,str):return ""
    value=re.sub(r"\s+"," ",value).strip()[:100]
    if publication_date(value):return value
    for fmt in ("%B %d, %Y","%b %d, %Y","%d %B %Y","%d %b %Y"):
        try:return datetime.strptime(value,fmt).date().isoformat()
        except ValueError:pass
    return ""

def extract_published(html):
    """Publication metadata only: never invent a date or use Last-Modified."""
    soup=BeautifulSoup(html,"html.parser")
    fields={"article:published_time","og:published_time","datepublished","pubdate","publishdate","publication_date","dc.date.issued","parsely-pub-date","sailthru.date","citation_publication_date","citation_date"}
    for m in soup.find_all("meta"):
        name=str(m.get("property") or m.get("name") or m.get("itemprop") or "").lower()
        if name in fields and (date:=normalize_publication_value(m.get("content"))):return date
    # Prefer article JSON-LD. Avoid dates from recommendations and comment lists.
    def find(obj,depth=0):
        if depth>5:return ""
        if isinstance(obj,list):
            for item in obj[:40]:
                if date:=find(item,depth+1):return date
        if isinstance(obj,dict):
            typ=obj.get("@type",[])
            typ=[typ] if isinstance(typ,str) else typ
            if isinstance(typ,list) and any(str(x).lower().endswith(("article","blogposting","report","posting","newsarticle")) for x in typ):
                if date:=normalize_publication_value(obj.get("datePublished")):return date
            if "@graph" in obj:return find(obj["@graph"],depth+1)
        return ""
    for tag in soup.select('script[type="application/ld+json"]')[:20]:
        raw=tag.string or tag.get_text()
        if len(raw)>100000:continue
        try:
            if date:=find(json.loads(raw)):return date
        except (ValueError,TypeError):pass
    for tag in soup.select('[itemprop="datePublished"], time.published, time.entry-date, time[pubdate]')[:15]:
        if date:=normalize_publication_value(tag.get("datetime") or tag.get("content") or tag.get_text(" ",strip=True)):return date
    # Explicit visible publication label, including dates late in articles.
    for node in soup.select("article, main")[:2] or [soup]:
        for match in re.finditer(r"(?im)^(?:published(?: on)?|publication date|posted(?: on)?)[ :]+([^\r\n]{4,80})$",node.get_text("\n",strip=True)):
            if date:=normalize_publication_value(match.group(1).strip()):return date
    return ""

def dated_contents(source):
    """Move a publication line to the header, preserving other body text."""
    lines=source.text.splitlines()
    date=source.published
    kept=[]
    for line in lines:
        match=re.fullmatch(r"\s*(?:Published(?: on)?|Publication date)\s*:\s*(.+)",line,re.I)
        if match:
            value=normalize_publication_value(match[1]) or (match[1] if re.fullmatch(r"\d{4}(?:-\d{1,2})?",match[1]) else "")
            if value:
                if not date:date=value
                a,b=publication_date(date),publication_date(value)
                if value==date or (a and b and a.date()==b.date()):continue
        kept.append(line)
    return date,kept


def parse_results(html):
    soup = BeautifulSoup(html, "html.parser")
    results, seen = [], set()
    for item in soup.select(".result"):
        link = item.select_one("a.result__a")
        if not link or not link.get("href"):
            continue
        url = urljoin("https://html.duckduckgo.com", link["href"])
        parsed = urlsplit(url)
        if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
            url = parse_qs(parsed.query).get("uddg", [""])[0]
        try:
            validate_url(url)
        except ValueError:
            continue
        if url in seen:
            continue
        seen.add(url)
        snippet = item.select_one(".result__snippet")
        results.append(Source(link.get_text(" ", strip=True)[:150], url,
                              snippet.get_text(" ", strip=True)[:700] if snippet else link.get_text(" ", strip=True)[:150], snippet_only=True))
        if len(results) >= MAX_CANDIDATES:
            break
    return results

def parse_lite(html):
    soup=BeautifulSoup(html,"html.parser")
    result=[]
    for a in soup.select("a.result-link[href]")[:MAX_CANDIDATES]:
        url=urljoin("https://lite.duckduckgo.com",a["href"])
        if (urlsplit(url).hostname or "").endswith("duckduckgo.com"):
            url=parse_qs(urlsplit(url).query).get("uddg",[""])[0]
        try:validate_url(url)
        except ValueError:continue
        row=a.find_parent("tr")
        snippet=""
        if row:
            nextrow=row.find_next_sibling("tr")
            if nextrow:
                node=nextrow.select_one(".result-snippet")
                if node:snippet=node.get_text(" ",strip=True)
        title=a.get_text(" ",strip=True)[:300]
        if title:result.append(Source(title,url,snippet[:700] or title,snippet_only=True,priority=2))
    return result

def parse_wiby(raw):
    """The small-web index is particularly useful for text-era sites."""
    from html import unescape
    try: rows=json.loads(raw)
    except ValueError:return []
    if not isinstance(rows,list):return []
    out=[]
    for row in rows[:MAX_CANDIDATES]:
        if not isinstance(row,dict):continue
        url=row.get("URL","");title=unescape(str(row.get("Title","")))
        if not title:continue
        try:validate_url(url)
        except (ValueError,TypeError):continue
        text=BeautifulSoup(unescape(str(row.get("Snippet","") or row.get("Description",""))),"html.parser").get_text(" ",strip=True)
        out.append(Source(title[:300],url,text[:1500] or title,snippet_only=True))
    return out

def extract_links(html, base):
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    root = soup.find("article") or soup.find("main") or soup
    seen, links = {base}, []
    for anchor in root.find_all("a", href=True):
        href = anchor["href"]
        if not href or href.startswith("#"):
            continue
        url = urljoin(base, href).split("#", 1)[0]
        label = anchor.get_text(" ", strip=True)
        if len(label) < 3 or url in seen:
            continue
        try:
            validate_url(url)
        except ValueError:
            continue
        seen.add(url)
        links.append((label[:120], url))
        if len(links) >= 18:
            break
    return links

def parse_bing(html):
    soup = BeautifulSoup(html, "html.parser")
    results, seen = [], set()
    for item in soup.select("li.b_algo"):
        link = item.select_one("h2 a[href]")
        if not link:
            continue
        url = link["href"]
        parsed = urlsplit(url)
        if parsed.hostname and parsed.hostname.endswith("bing.com") and parsed.path.startswith("/ck/"):
            encoded = parse_qs(parsed.query).get("u", [""])[0]
            if encoded.startswith("a1"):
                try:
                    encoded = encoded[2:]
                    url = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
                except (ValueError, UnicodeError):
                    continue
        try:
            validate_url(url)
        except ValueError:
            continue
        if url in seen:
            continue
        seen.add(url)
        snippet = item.select_one(".b_caption p") or item.find("p")
        results.append(Source(link.get_text(" ", strip=True)[:150], url,
                              snippet.get_text(" ", strip=True)[:700] if snippet else link.get_text(" ", strip=True)[:150], snippet_only=True))
        if len(results) >= MAX_CANDIDATES:
            break
    return results

# Reject navigation / consent redirects and irrelevant results, rather than
# mistaking a search provider's homepage or challenge for an article.
def generic_page(url, title="", body=""):
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    path = p.path.rstrip("/")
    if host.startswith(("consent.", "accounts.", "sorry.")):
        return True
    if (host in ("google.com", "www.google.com", "bing.com", "www.bing.com", "duckduckgo.com",
                 "x.com", "twitter.com", "www.x.com") and path in ("", "/search", "/webhp")):
        return True
    if host.endswith(".google.com") and host != "news.google.com" and path in ("", "/search", "/webhp"):
        return True
    return bool(re.fullmatch(r"(google|bing|duckduckgo|access denied|just a moment[.!]*|captcha|sign in|403 forbidden|robot check)", title.strip(), re.I))

def section_url(url):
    """Recognize obvious publisher indexes, not article paths below them."""
    p=urlsplit(url)
    parts=[x for x in p.path.lower().strip("/").split("/") if x]
    if not parts:return not p.query
    if len(parts)<=2 and parts[0] in ("category","categories","tag","tags","topic","topics","section","sections","search","author","authors"):
        return True
    # /news and /articles alone are indexes; /news/<article> is not.
    return len(parts)==1 and parts[0] in ("news","articles","latest","blog","press","headlines","technology","science","business")


def section_candidates(html,base,query,limit=8):
    """Collect real, relevant article links from a publisher section."""
    soup=BeautifulSoup(html,"html.parser")
    result=[]
    host=(urlsplit(base).hostname or "").removeprefix("www.")
    seen=set()
    cards=soup.select("article")
    anchors=[a for card in cards for a in card.select("a[href]")] if len(cards)>1 else soup.select("a[href]")
    for a in anchors[:1000]:
        try:
            url=urljoin(base,a["href"]).split("#",1)[0]
            validate_url(url)
            if url in seen or section_url(url) or (urlsplit(url).hostname or "").removeprefix("www.")!=host:continue
        except (ValueError,TypeError):continue
        if re.search(r"/(?:video|videos)/",urlsplit(url).path,re.I):continue
        title=" ".join((a.get_text(" ",strip=True) or a.get("aria-label") or "").split())
        if len(title)<25 or len(title.split())<4:continue
        if not title or generic_page(url,title):continue
        card=a.find_parent("article")
        heading=(card.find(["h1","h2","h3"]) if card else None)
        if heading:
            heading_title=" ".join(heading.get_text(" ",strip=True).split())
            if len(heading_title)>=25:title=heading_title
        snippet=card.get_text(" ",strip=True)[:700] if card else title
        date=""
        if card:
            d=card.find("time")
            if d:date=normalize_publication_value(d.get("datetime") or d.get_text(" ",strip=True))
        item=Source(title[:300],url,snippet,published=date,snippet_only=True,kind="feed",publisher_url=base)
        if relevance(item,query):
            result.append(item);seen.add(url)
    return sorted(result,key=lambda x:relevance(x,query),reverse=True)[:limit]


def query_terms(query):
    words = set(re.findall(r"[\w]+", query.casefold()))
    words -= QUESTION_STOP | {"news", "latest", "recent", "today", "updates", "current", "new", "week", "days", "past", "last"}
    return words

def broader_news_query(query):
    """Drop only generic coverage qualifiers, never a named subject.
    Use this fallback only for dated news after no exact matches survive.
    """
    if re.search(r"https?://|\bsite:", query, re.I):
        return ""
    topic = re.sub(r"\b(research|reports?|articles?|headlines|coverage|developments|information)\b", " ", query, flags=re.I)
    if topic == query:
        return ""
    topic = re.sub(r"\b(news|latest|recent|today|updates|current|new|this week|last week|past week)\b", " ", topic, flags=re.I)
    topic = " ".join(topic.split())
    return topic if query_terms(topic) and query_terms(topic) < query_terms(query) else ""


def mark_related(source, topic):
    """Preserve provenance even when a result is opened on the publisher."""
    if topic:
        source.related_query = topic
        note = "Broader topic result: " + topic
        if note not in source.text.splitlines()[:4]:
            source.text = note + "\n" + source.text
    return source


def expanded_query(query):
    # The short acronym alone commonly surfaces unrelated companies and tokens.
    return re.sub(r"\bAGI\b", "artificial general intelligence", query, flags=re.I) if re.search(r"\bAGI\b", query, re.I) else query

def relevance(source, query):
    terms = query_terms(query)
    # AGI is also a cryptocurrency ticker. Do not silently change the
    # subject of an AI query to a coin-price or token-trading result.
    if "agi" in terms and not (terms & {"crypto", "cryptocurrency", "coin", "token", "memecoin", "price", "trading"}):
        finance = source.title + " " + source.url + " " + source.text[:700]
        if re.search(r"\b(memecoin|crypto market data|cryptocurrency|token price|agi token|digital.assets|price today|live chart)\b", finance, re.I):
            return 0
        # The acronym also names cargo companies, garment brands and tickers.
        # Require an AI context when the phrase is not spelled out.
        if not re.search(r"\b(artificial general intelligence|artificial intelligence|AI|OpenAI|DeepMind|Anthropic|GPT(?:-\d+)?|LLM|large language model|machine learning|neural network|superintelligence|reasoning model|intelligent systems|ARC-AGI|Nvidia|AGI research|AGI development|AGI breakthrough)\b", finance, re.I):
            return 0
    title = set(re.findall(r"\w+", source.title.casefold()))
    address = set(re.findall(r"\w+", unquote(source.url).casefold()))
    body = set(re.findall(r"\w+", source.text.casefold()))
    if "agi" in terms:
        terms.remove("agi")
        if "agi" in title or {"artificial", "general", "intelligence"} <= title:
            title.add("agi")
        if "agi" in body or {"artificial", "general", "intelligence"} <= body:
            body.add("agi")
        terms.add("agi")
    if not terms:
        return 1
    matches = len(terms & (title | body | address))
    if matches < (len(terms) if len(terms) <= 2 else max(2, (2*len(terms)+2)//3)):
        return 0
    return 4*len(terms & title) + matches + len(terms & address) + (3 if matches==len(terms) else 0)

def feed_content(raw, base):
    """Readable paragraphs and links supplied by the feed itself, not fetched elsewhere."""
    soup = BeautifulSoup(raw or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "form"]):
        tag.decompose()
    lines = [" ".join(x.split()) for x in soup.get_text("\n", strip=True).splitlines()]
    # Inline markup is often used within a paragraph; keep it together.
    paras = [" ".join(p.get_text(" ", strip=True).split()) for p in soup.find_all(["p", "h2", "h3", "li", "blockquote"]) if not p.find_parent(["p", "li", "blockquote"])]
    result = "\n\n".join(re.sub(r"\s+([,.;!?])",r"\1",x) for x in (paras or lines) if x)[:18000]
    links = []
    for a in soup.select("a[href]")[:50]:
        title = " ".join(a.get_text(" ", strip=True).split())
        url = urljoin(base, a["href"])
        try: validate_url(url)
        except (ValueError,TypeError): continue
        if title and all(u != url for _,u in links):
            links.append((title[:120],url))
        if len(links)>=10: break
    return result,links

def feed_images(raw,base):
    if not raw or "<img" not in raw.lower():return []
    out=[]
    for img in BeautifulSoup(raw,"html.parser").select("img[src]")[:20]:
        url=urljoin(base,img.get("src",""))
        try:validate_url(url)
        except (ValueError,TypeError):continue
        if any(x in url.lower() for x in ("logo","avatar","pixel","spacer","feedburner")) or any(u==url for _,u in out):continue
        out.append((str(img.get("alt") or "Publisher image")[:120],url))
        if len(out)>=8:break
    return out

def parse_json_feed(raw, base="", limit=MAX_CANDIDATES):
    try: data=json.loads(raw)
    except (ValueError,TypeError):return []
    if not isinstance(data,dict) or not str(data.get("version","")).startswith("https://jsonfeed.org/version/"):return []
    result=[];seen=set()
    for item in (data.get("items") or [])[:limit*2]:
        if not isinstance(item,dict):continue
        url=urljoin(base,item.get("url") or item.get("external_url") or "")
        try:validate_url(url)
        except (ValueError,TypeError):continue
        if url==base or url in seen:continue
        body,links=feed_content(item.get("content_html") or item.get("content_text") or item.get("summary") or "",url)
        title=" ".join(str(item.get("title") or "").split())[:300] or body[:120]
        if not title:continue
        seen.add(url)
        result.append(Source(title,url,str(item.get("summary") or body or title)[:1500],
            links=[("Open source URL",url)]+[(l,u) for l,u in links if u!=url],
            published=str(item.get("date_published") or item.get("date_modified") or "")[:80],
            snippet_only=True,publisher=str(data.get("title") or urlsplit(url).hostname or "")[:100],
            publisher_url=data.get("home_page_url") or base,kind="feed",feed_body=body,
            images=feed_images(item.get("content_html") or "",url)))
        if len(result)>=limit:break
    return result

def safe_feed_xml(raw):
    """Reject actual DTD/entity declarations, not HTML inside RSS CDATA.

    Preflight with Expat before incremental ElementTree parsing. A truncated
    or malformed suffix may still contain complete earlier feed entries.
    The parser rejects DTDs before processing any entity declarations.
    """
    parser=expat.ParserCreate()
    def reject(*args):raise ValueError("Forbidden XML declaration")
    parser.StartDoctypeDeclHandler=reject
    parser.EntityDeclHandler=reject
    parser.ExternalEntityRefHandler=reject
    try:parser.Parse(raw,False)
    except ValueError:return False
    except expat.ExpatError:pass
    return True


def parse_feed(raw, base="", limit=MAX_CANDIDATES):
    """RSS 2, RSS 1 and Atom; retain complete items in bounded/truncated feeds."""
    if raw.lstrip().startswith("{"):
        return parse_json_feed(raw,base,limit)
    if not safe_feed_xml(raw):
        return []
    def local(tag):
        return tag.rsplit("}",1)[-1].lower()
    def cleaned(text, length):
        if "<" in text:
            text = BeautifulSoup(text,"html.parser").get_text(" ",strip=True)
        return re.sub(r"\s+"," ",text).strip()[:length]
    results, seen = [], set()
    parser=ET.XMLPullParser(events=("end",))
    try:
        for offset in range(0,len(raw),4096):
            parser.feed(raw[offset:offset+4096])
            for _, item in parser.read_events():
                if local(item.tag) not in ("item","entry"):
                    continue
                children={local(c.tag): c for c in item}
                def child_text(name):
                    child=children.get(name)
                    return "".join(child.itertext()) if child is not None else ""
                label=cleaned(child_text("title"),300)
                link=next((c for c in item if local(c.tag)=="link" and c.get("rel","alternate")=="alternate"),None)
                url=(link.get("href") or link.text or "") if link is not None else ""
                url=urljoin(base,url)
                try:
                    parsed=urlsplit(url)
                except ValueError:
                    continue
                if parsed.hostname in ("bing.com","www.bing.com") and parsed.path=="/news/apiclick.aspx":
                    url=parse_qs(parsed.query).get("url",[""])[0]
                try:
                    validate_url(url)
                except ValueError:
                    continue
                if not label or not url or url==base or url in seen:
                    continue
                seen.add(url)
                summary=child_text("description") or child_text("summary")
                snippet=cleaned(summary,1500)
                content=child_text("encoded") or child_text("content")
                body,embedded=feed_content(content or summary,url)
                # Only a native publisher feed's summary qualifies as that
                # publisher's supplied text. Search RSS descriptions are excerpts.
                same_host=bool(base and (urlsplit(base).hostname or "").removeprefix("www.")==(urlsplit(url).hostname or "").removeprefix("www."))
                if not content and not same_host or (urlsplit(url).hostname or "")=="news.google.com":
                    body=""
                date=child_text("pubdate") or child_text("published") or child_text("updated")
                source=children.get("source")
                publisher=child_text("source") or (urlsplit(base).hostname or "" if base else "")
                publisher_url=source.get("url","") if source is not None else ""
                if publisher_url:
                    try:
                        validate_url(publisher_url)
                    except ValueError:
                        publisher_url=""
                if not publisher_url and base:
                    pp=urlsplit(base)
                    publisher_url=f"{pp.scheme}://{pp.netloc}/"
                results.append(Source(label,url,snippet or body[:700] or label,links=[("Open source URL",url)]+[(l,u) for l,u in embedded if u!=url],published=date[:80],
                                      snippet_only=True,publisher=publisher[:100],publisher_url=publisher_url,kind="feed",feed_body=body,images=feed_images(content or summary,url)))
                if len(results)>=limit:
                    return results
                item.clear()
    except ET.ParseError:
        # Complete earlier items are still usable if the stream hit the byte cap.
        pass
    return results

def deduplicate(sources, query, news=False):
    def rank(s):
        # Favor articles directly readable by vintage clients over opaque news
        # redirect URLs, but still retain useful recent feed headlines.
        score = relevance(s, query)
        if score: score += s.priority
        if news and s.published:
            date=publication_date(s.published)
            if date and 0 <= (datetime.now(timezone.utc)-date).total_seconds()/86400 <= 7:
                score += 2
        if not s.snippet_only:
            score += 2
        if news and not (query_terms(query) & {"market","size","forecast","stock","investment","business"}):
            if re.search(r"\b(market size|cagr|press release|market forecast)\b", s.title, re.I):
                score -= 2
        if news and s.snippet_only and urlsplit(s.url).hostname == "news.google.com":
            score -= 1
        if news and re.search(r"\b(YouTube|video)\b", s.publisher, re.I):
            score -= 1
        return score
    result, seen_urls, seen_titles = [], set(), set()
    for s in sorted(sources, key=rank, reverse=True):
        if not s.title or not relevance(s, query) or generic_page(s.url, s.title):
            continue
        if news and s.published and not re.search(r"\b(?:19|20)\d{2}\b", query):
            date=publication_date(s.published)
            if date and not -2 <= (datetime.now(timezone.utc)-date).total_seconds()/86400 <= 30:
                continue
        p = urlsplit(s.url)
        key = (p.hostname, p.path.rstrip("/"))
        # Opaque query-only documents can have distinct IDs.
        if not p.path.strip("/") or p.hostname=="news.ycombinator.com":
            key += (p.query,)
        title = re.sub(r"\W+", " ", s.title.casefold()).strip()
        if key in seen_urls or title in seen_titles:
            continue
        seen_urls.add(key)
        seen_titles.add(title)
        result.append(s)
    return result

async def public_wiki_page(session, source):
    """Use the host's public read-only MediaWiki API for known wiki hosts."""
    url=validate_url(source.url)
    parsed=urlsplit(url)
    host=parsed.hostname or ""
    if not host.endswith((".fandom.com",".wiki.gg")) or not parsed.path.startswith("/wiki/"):
        return None
    page=unquote(parsed.path[6:]).replace("_"," ")
    if not page or len(page)>300:return None
    endpoint="https://"+host+"/api.php"
    raw,_=await fetch(session,endpoint,{"action":"parse","page":page,"prop":"text|displaytitle","redirects":"1","format":"json","formatversion":"2"})
    doc=json.loads(raw)
    if not isinstance(doc,dict) or not isinstance(doc.get("parse"),dict):return None
    record=doc["parse"]
    html=record.get("text","")
    if isinstance(html,dict):html=html.get("*","")
    if not isinstance(html,str) or not html:return None
    def render():
        soup=BeautifulSoup(html,"html.parser")
        body=soup.select_one(".mw-parser-output") or soup
        for tag in body.select("script,style,.mw-editsection,.reference,.navbox,.toc,.pi-image,.wikia-gallery"):tag.decompose()
        # The wiki's infoboxes and tables often contain the most useful facts.
        rows=[]
        for tag in body.find_all(["h1","h2","h3","h4","p","li","dt","dd","tr","div"]):
            if tag.name=="div" and "pi-data" not in tag.get("class",[]):continue
            if tag.find_parent("tr") or tag.find_parent(class_="pi-data"):continue
            if tag.name=="li" and tag.find_parent("li"):continue
            if tag.name=="tr":
                line=" | ".join(x.get_text(" ",strip=True) for x in tag.find_all(["th","td"],recursive=False))
            else:line=tag.get_text(" ",strip=True)
            line=re.sub(r"\s+"," ",line).strip()
            if line and (not rows or rows[-1]!=line):rows.append(line)
        text="\n".join(rows) or body.get_text(" ",strip=True)
        return text[:18000],extract_links(str(body),url)
    body,links=await asyncio.to_thread(render)
    if not body:return None
    from media_station import image_links
    title=str(record.get("title") or page)
    # Catalog only the publicly reachable wiki host, never user queries.
    if len(_public_wikis)>=128 and host not in _public_wikis:
        _public_wikis.pop(next(iter(_public_wikis)))
    _public_wikis[host]=re.sub(r"[-_.]+"," ",host.split(".")[0]).casefold()
    return Source(title+" | "+host,url,body,links,published=source.published,
                  opened=True,images=await asyncio.to_thread(image_links,html,url),priority=source.priority)

async def public_wiki_search(session, query):
    """Native search using an explicit site: filter or a previously read wiki."""
    match=re.search(r"(?:^|\s)site:([a-z0-9.-]+)(?=\s|$)",query,re.I)
    host=""
    term=query
    if match:
        host=match[1].casefold()
        term=(query[:match.start()]+" "+query[match.end():]).strip()
    else:
        normalized=" ".join(re.findall(r"\w+",query.casefold()))
        for candidate,alias in sorted(_public_wikis.items(),key=lambda x:-len(x[1])):
            if alias and normalized.startswith(alias+" "):
                host=candidate;term=normalized[len(alias):].strip();break
    if not host.endswith((".fandom.com",".wiki.gg")) or not term:return []
    try:
        raw,_=await fetch(session,"https://"+host+"/api.php",{"action":"query","list":"search","srsearch":term[:200],"srnamespace":"0","srlimit":"12","format":"json","formatversion":"2"})
        from urllib.parse import quote
        out=[]
        for item in json.loads(raw).get("query",{}).get("search",[])[:12]:
            title=item.get("title","")
            if not isinstance(title,str) or not title:continue
            url="https://"+host+"/wiki/"+quote(title.replace(" ","_"),safe="")
            label=title+" | "+host
            snippet=BeautifulSoup(str(item.get("snippet","")),"html.parser").get_text(" ",strip=True)
            out.append(Source(label,url,snippet or title,snippet_only=True,priority=5))
        return out
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,AttributeError):return []

async def bounded_group(coros, seconds, defaults=None):
    """Return completed results in order, even when another provider stalls."""
    tasks=[asyncio.create_task(coro) for coro in coros]
    if not tasks:return []
    try:
        done,pending=await asyncio.wait(tasks,timeout=seconds)
        values=[]
        for i,task in enumerate(tasks):
            default=defaults[i] if defaults is not None else []
            if task not in done or task.cancelled():values.append(default)
            else:
                try:values.append(task.result())
                except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError):values.append(default)
        return values
    finally:
        for task in tasks:
            if not task.done():task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)

def unavailable_page(source, message):
    return Source(source.url[:150],source.url,message,opened=True,kind="unavailable")

def substack_profile(url):
    parsed=urlsplit(url)
    return (parsed.hostname in ("substack.com","www.substack.com") and
            re.fullmatch(r"/@[A-Za-z0-9_-]+(?:/posts)?/?",parsed.path) is not None)

def substack_publications(html, profile_url):
    """Only take publications owned by the requested profile, not subscriptions."""
    soup=BeautifulSoup(html,"html.parser")
    script=soup.find("script",id="preloads-json",type="application/json")
    if not script or not script.string:return []
    try:
        data=json.loads(script.string)
        profile=data.get("profile")
        if not isinstance(profile,dict):return []
        handle=urlsplit(profile_url).path.split("/")[1][1:]
        if str(profile.get("handle","")).casefold()!=handle.casefold():return []
        pub=profile.get("primaryPublication")
        if not isinstance(pub,dict):return []
        if profile.get("id") is None or profile.get("id") not in (pub.get("author_id"),pub.get("primary_user_id"),pub.get("user_id")):
            return []
        name=str(pub.get("name") or handle)[:150]
        hosts=[]
        custom=pub.get("custom_domain")
        sub=pub.get("subdomain")
        if isinstance(custom,str) and re.fullmatch(r"[a-zA-Z0-9.-]+",custom):
            hosts.append(custom)
        if isinstance(sub,str) and re.fullmatch(r"[a-zA-Z0-9-]+",sub):
            hosts.append(sub+".substack.com")
        return [(name,"https://"+host+"/feed") for host in hosts]
    except (ValueError,TypeError,AttributeError):return []

async def substack_entries(session,source,html,final):
    """Open actual public RSS from an author profile or publication homepage."""
    target=[]
    if substack_profile(final):
        target=await asyncio.to_thread(substack_publications,html,final)
        if not target:
            return [unavailable_page(source,"No public newsletter could be identified for this Substack profile. Try the author's publication URL or /feed.")]
    else:
        p=urlsplit(final)
        if p.path.rstrip("/") not in ("","/archive","/posts"):return None
        if not (p.hostname and p.hostname.endswith(".substack.com")) and not (
                'id="preloads-json"' in html and ('substackcdn.com' in html or 'substack.com' in html)):
            return None
        soup=BeautifulSoup(html,"html.parser")
        # Custom domains advertise their public feed in a standard HTML link.
        for link in soup.find_all("link",rel="alternate",type="application/rss+xml"):
            href=urljoin(final,link.get("href",""))
            if urlsplit(href).hostname==p.hostname:
                target.append((soup.title.get_text(strip=True) if soup.title else p.hostname,href))
        if not target and p.hostname and p.hostname.endswith(".substack.com"):
            target=[(p.hostname,f"https://{p.hostname}/feed")]
        if not target:return None
    for name,url in target[:2]:
        try:
            raw,feed_url=await asyncio.wait_for(fetch(session,url),7)
            entries=await asyncio.to_thread(parse_feed,raw,feed_url,MAX_RESULTS)
            if entries:
                for entry in entries:
                    entry.publisher=name[:100]
                    entry.publisher_url=urljoin(feed_url,"/")
                    entry.text="Public newsletter preview: "+entry.text
                return entries
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):continue
    return [unavailable_page(source,"The publication's public RSS feed was unavailable. No article text returned.")]

async def retrieve(query, report_failure=False):
    from singularity import is_dashboard,overview
    if is_dashboard(query.strip()) or query.strip().casefold().rstrip("/")=="singularity-index.org":
        return [overview()]
    direct = re.findall(r"https?://[^\s<>]+", query)
    if not direct and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s]*)?",query.strip()):
        direct=["https://"+query.strip()]
    news = bool(re.search(r"\b(news|latest|recent|today|updates|current)\b", query, re.I)) and not direct
    expanded = expanded_query(query[:300])
    broader = ""
    async with web_session() as session:
        # Explicit wiki site searches require no generic search engine.
        if not direct and re.search(r"(?:^|\s)site:[a-z0-9.-]+\.(?:fandom\.com|wiki\.gg)(?=\s|$)",query,re.I):
            return await public_wiki_search(session,query)
        async def search(endpoint, parser, params):
            try:
                html, _ = await fetch(session, endpoint, params)
                return await asyncio.to_thread(parser, html)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                return []
        if direct:
            results = [Source(url[:150], url.rstrip(".,)"), "") for url in direct[:MAX_RESULTS]]
        else:
            from source_index import curated, parse_hn
            if news:
                topic = re.sub(r"\b(news|latest|recent|today|updates|current)\b", "", expanded, flags=re.I).strip() or expanded
                searches = [
                    search("https://www.bing.com/news/search", parse_feed, {"q":topic,"format":"rss","setlang":"en-US","cc":"US"}),
                    search("https://news.google.com/rss/search", parse_feed, {"q":topic+" when:7d","hl":"en-US","gl":"US","ceid":"US:en"}),
                ]
                if expanded.casefold()!=query[:300].casefold():
                    acronym = re.sub(r"\b(news|latest|recent|today|updates|current)\b", "", query[:300], flags=re.I).strip()
                    if acronym and acronym.casefold() != topic.casefold():
                        searches.append(search("https://news.google.com/rss/search", parse_feed, {"q":acronym+" when:7d","hl":"en-US","gl":"US","ceid":"US:en"}))
            else:
                searches = [
                    search("https://html.duckduckgo.com/html/", parse_results, {"q":expanded,"kl":"us-en"}),
                    search("https://lite.duckduckgo.com/lite/", parse_lite, {"q":expanded,"kl":"us-en"}),
                    search("https://wiby.me/json/",parse_wiby,{"q":expanded}),
                    search("https://www.bing.com/search", parse_bing, {"q":expanded,"setlang":"en-US","cc":"US"}),
                    search("https://www.bing.com/search", parse_feed, {"q":expanded,"format":"rss","setlang":"en-US","cc":"US"}),
                ]
                if expanded.casefold()!=query[:300].casefold():
                    searches.extend([
                        search("https://html.duckduckgo.com/html/",parse_results,{"q":query[:300],"kl":"us-en"}),
                        search("https://www.bing.com/search",parse_feed,{"q":query[:300],"format":"rss","setlang":"en-US","cc":"US"}),
                    ])
            topic = re.sub(r"\b(news|latest|recent|today|updates|current)\b", "", query, flags=re.I).strip() or query
            hn_endpoint="https://hn.algolia.com/api/v1/"+("search_by_date" if news else "search")
            searches.append(search(hn_endpoint,parse_hn,{"query":topic,"tags":"story","hitsPerPage":"30"}))
            if expanded_query(topic)!=topic:
                searches.append(search(hn_endpoint,parse_hn,{"query":expanded_query(topic),"tags":"story","hitsPerPage":"30"}))
            searches.append(curated(query,news))
            if not news:searches.append(public_wiki_search(session,query))
            groups = await bounded_group(searches,7.5)
            pool=[x for group in groups for x in group]
            ranked=deduplicate(pool,query,news)
            # If no exact dated coverage survived, keep the actual subject
            # and broaden only generic coverage qualifiers (e.g. AGI research
            # -> AGI). Do not silently drop a specific search term.
            alternate=broader_news_query(query) if news and not ranked else ""
            if alternate:
                broad=deduplicate([x for x in pool if publication_date(x.published)],alternate,True)
                if len(broad)<TARGET_RESULTS:
                    extra=[search("https://news.google.com/rss/search",parse_feed,
                                  {"q":alternate+" when:7d","hl":"en-US","gl":"US","ceid":"US:en"}),
                           search(hn_endpoint,parse_hn,{"query":alternate,"tags":"story","hitsPerPage":"30"})]
                    groups.extend(await bounded_group(extra,3))
                    pool=[x for group in groups for x in group]
                    ranked=deduplicate(pool,query,news)
                    broad=deduplicate([x for x in pool if publication_date(x.published)],alternate,True)
                if not ranked and broad:
                    broader=query=alternate
                    ranked=broad
            # If providers are sparse or returned mostly category pages,
            # supplement with independent news/reference results.
            if not broader and len([item for item in ranked if not section_url(item.url)])<TARGET_RESULTS:
                extra=[search("https://news.google.com/rss/search",parse_feed,{"q":expanded,"hl":"en-US","gl":"US","ceid":"US:en"})]
                if not news:extra.append(wiki_evidence(expanded))
                groups.extend(await bounded_group(extra,3))
                ranked=deduplicate([x for group in groups for x in group],query,news)
            # Prefer concrete article/document URLs; leave a bounded budget
            # to resolve category links instead of returning teaser pages.
            results=[x for x in ranked if not section_url(x.url)][:MAX_OPEN_CANDIDATES]
            results+= [x for x in ranked if section_url(x.url)][:4]
        sections=[]
        async def enrich(source,expand=True):
            if source.text and not source.snippet_only and not direct and (source.opened or not section_url(source.url)):
                return source
            # Google News RSS redirect links often resolve to a consent or JS
            # page, not the publisher. Preserve labeled headlines instead.
            if not direct and urlsplit(source.url).hostname == "news.google.com":
                return source
            try:
                validate_url(source.url)
                try:
                    native=await asyncio.wait_for(public_wiki_page(session,source),4)
                except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError):
                    native=None
                if native:return native
                html, final = await asyncio.wait_for(fetch(session, source.url),7)
                if direct:
                    publications=await substack_entries(session,source,html,final)
                    if publications is not None:
                        sections.extend(publications)
                        return None
                if direct and re.match(r"\s*(?:<\?xml[^>]*>\s*)?<(?:rss|feed|rdf:RDF)\b",html,re.I):
                    feed_entries=parse_feed(html,final,limit=20)
                    if feed_entries:
                        return Source("Feed index",final,"Select an entry from the links below.",
                                      [(entry.title,entry.url) for entry in feed_entries],opened=True)
                title, body = await asyncio.to_thread(extract_text, html, "", 18000)
                if generic_page(final,title,body) or re.search(r"^(?:access denied|just a moment|checking your browser|enable javascript|subscribe to continue)",body,re.I):
                    return source if not direct and not section_url(source.url) else (unavailable_page(source,"Website returned a login, consent, or access-block page; article text unavailable.") if report_failure and direct else None)
                if not direct and section_url(final):
                    # A general site-search homepage is a legitimate
                    # navigation result, unlike a feed headline pointing there.
                    if not news and source.kind=="web" and not urlsplit(final).path.strip("/") and body and not generic_page(final,title,body) and relevance(Source(title,final,body),query):
                        return Source(title or source.title,final,body,await asyncio.to_thread(extract_links,html,final),opened=True)
                    if expand and not generic_page(final,title,body):
                        sections.extend(await asyncio.to_thread(section_candidates,html,final,query))
                    return None
                if direct and section_url(final):
                    # An article-list page must not be reduced to the first
                    # <article> card's teaser. Open the actual card URLs.
                    entries=await asyncio.to_thread(section_candidates,html,final,"",MAX_RESULTS)
                    if entries and urlsplit(final).path.strip("/"):
                        sections.extend(entries)
                        return None
                    links=[(item.title,item.url) for item in entries] or await asyncio.to_thread(extract_links,html,final)
                    if not urlsplit(final).path.strip("/"):
                        # A normal website homepage is a document, not
                        # necessarily a publisher section; preserve text and images.
                        links=await asyncio.to_thread(extract_links,html,final) or links
                        from media_station import image_links
                        return Source(title or source.title,final,body or "Select a linked page.",links,
                                      opened=True,images=await asyncio.to_thread(image_links,html,final))
                    return Source(title or source.title, final,
                                  "Publisher index. Enter opens linked pages." if links else "No linked pages were available.",
                                  links,opened=True)
                candidate = Source(title or source.title, final, body, published=await asyncio.to_thread(extract_published,html) or source.published, publisher=source.publisher, publisher_url=source.publisher_url, kind=source.kind, opened=True, priority=source.priority, feed_body=source.feed_body)
                if not body or generic_page(final, title, body) or urlsplit(final).hostname == "news.google.com" or re.search(r"^(?:access denied|just a moment|checking your browser|enable javascript|subscribe to continue)",body,re.I):
                    return source if not direct and not section_url(source.url) else (unavailable_page(source,"The website did not return readable article text.") if report_failure and direct else None)
                if not direct and not relevance(candidate, query):
                    # Redirected to an unrelated article (rather than an
                    # inaccessible article); discard instead of preserving.
                    return source if source.priority else None
                # Some article hosts serve JS shells containing only a title.
                # Keep the original search excerpt rather than claiming to have
                # read the full article.
                if not direct and (len(body) < 120 or body.casefold().strip() == title.casefold().strip()):
                    return source
                candidate.links = [(l,u) for l,u in source.links if u not in (source.url,final)] + await asyncio.to_thread(extract_links, html, final)
                from media_station import image_links
                candidate.images = await asyncio.to_thread(image_links, html, final)
                return candidate
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
                if not direct:return source if not section_url(source.url) else None
                if report_failure:
                    if isinstance(exc,aiohttp.ClientResponseError):
                        message=f"Website returned HTTP {exc.status}. Article text unavailable."
                    elif isinstance(exc,asyncio.TimeoutError):message="Website timed out. Article text unavailable."
                    elif isinstance(exc,ValueError):message="URL rejected or unsupported. Only public HTTP(S) documents can be opened."
                    else:message="Website connection failed. Article text unavailable."
                    return unavailable_page(source,message)
                return None
        # Limit simultaneous network fetches without reducing result quality.
        gate=asyncio.Semaphore(8)
        async def one(s,expand=True):
            async with gate:return await enrich(s,expand)
        if direct:
            enriched=await asyncio.gather(*(one(s) for s in results))
        else:
            eager=[s for s in results if not section_url(s.url)][:8]+[s for s in results if section_url(s.url)]
            deferred=[s for s in results if s not in eager and not section_url(s.url)]
            # Preserve the remaining result pool without waiting for every
            # publisher request. Opening a result fetches its page on demand.
            enriched=await bounded_group([one(s) for s in eager],4.5,[s if not section_url(s.url) else None for s in eager])+deferred
        if sections and not direct:
            known={item.url for item in enriched if item}
            additional=[item for item in deduplicate(sections,query,news) if item.url not in known][:8]
            enriched.extend(additional)
        if direct:
            return [s for s in enriched if s and s.text]+sections[:MAX_RESULTS]
        # A provider may supply only a title and a valid target URL.
        for s in enriched:
            if s and not s.text and s.snippet_only:s.text=s.title
        results = deduplicate([s for s in enriched if s and s.text and (not broader or publication_date(s.published))], query, news)[:MAX_RESULTS]
        for s in results:
            if s.snippet_only:
                if not any(u==s.url for _,u in s.links): s.links.insert(0,("Open source URL",s.url))
                prefix = "Headline preview (open to try publisher):" if urlsplit(s.url).hostname == "news.google.com" else "Search excerpt (full article unavailable):"
                s.text = prefix + "\n" + s.text
            if s.publisher:
                s.text = "Publisher: " + s.publisher + "\n" + s.text
            if s.published:
                s.text = "Published: " + s.published + "\n" + s.text
            if broader:mark_related(s,broader)
        return results

# Search engine inputs should be topic keywords, not the whole instruction
# sent to an assistant. In particular, "answer in one sentence" should never
# become a web search term.
QUESTION_STOP = frozenset("what when where who which why how was were is are am did does do can could would should will the a an of to for in at on by with about tell give me please answer explain year i you it they their this that these those be been have has had and or use your tool make follow-up before answering cite sources citations".split())

def search_query(question, history=()):
    question = question.strip()
    if re.search(r"https?://", question):
        return question[:300]
    first = re.split(r"[?!]\s*|\.\s+(?:answer|please|give|explain|respond|use|keep)\b", question, maxsplit=1, flags=re.I)[0]
    words = re.findall(r"[\w'-]+", first)
    useful = [word for word in words if word.casefold() not in QUESTION_STOP]
    query = " ".join(useful).strip() or first
    if len(useful) <= 2 and history:
        for item in reversed(history):
            if isinstance(item, dict) and item.get("speaker") in ("You", "User"):
                prior = str(item.get("text", ""))[:150]
                if prior and prior != question:
                    query = search_query(prior) + " " + query
                    break
    return query[:300]

async def wiki_evidence(query):
    """Stable, independent factual retrieval from the public MediaWiki API."""
    if re.search(r"https?://", query):
        return []
    from urllib.parse import quote
    base = "https://en.wikipedia.org/w/api.php"
    async with web_session() as session:
        try:
            raw, _ = await fetch(session, base, {"action":"query", "format":"json", "formatversion":"2",
                                                  "list":"search", "srsearch":query, "srlimit":"2"})
            titles = [result["title"] for result in json.loads(raw).get("query", {}).get("search", [])]
            if not titles:
                return []
            raw, _ = await fetch(session, base, {"action":"query", "format":"json","formatversion":"2",
                   "titles":"|".join(titles), "prop":"extracts|extlinks", "exintro":"1", "explaintext":"1", "exlimit":"2", "ellimit":"12", "redirects":"1"})
            pages = json.loads(raw).get("query", {}).get("pages", [])
            result = []
            for page in pages:
                if not page.get("extract"):
                    continue
                links = []
                for link in page.get("extlinks", [])[:12]:
                    url = link.get("url", "")
                    try:
                        validate_url(url)
                    except ValueError:
                        continue
                    parsed = urlsplit(url)
                    links.append(((parsed.hostname + parsed.path)[:120], url))
                result.append(Source(page["title"] + " (Wikipedia)", "https://en.wikipedia.org/wiki/" + quote(page["title"].replace(" ","_")), page["extract"][:4000], links))
            return result
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError):
            return []

def short_publication_date(value):
    """Preserve month/year precision; don't turn a year-only record into January."""
    if not isinstance(value,str):return ""
    value=value.strip()
    if re.fullmatch(r"\d{4}",value):return value
    # PubMed journal issues often use YYYY Mon DD or YYYY Mon, not ISO.
    # Do not infer a month from a season, range, or year-only record.
    journal=re.fullmatch(r"(\d{4})[ /]+([A-Za-z]+|\d{1,2})(?:[ /]+\d{1,2})?",value)
    if journal:
        year=int(journal[1]);token=journal[2]
        try:
            month=int(token) if token.isdigit() else next(i for i in range(1,13) if token.casefold() in (datetime(2000,i,1).strftime("%b").casefold(),datetime(2000,i,1).strftime("%B").casefold()))
            if 1<=month<=12:return f"{month:02d}/{year%100:02d}"
        except (ValueError,StopIteration):pass
        return str(year)
    match=re.match(r"^(\d{4})[-/](\d{1,2})(?:[-/](\d{1,2})(?:[T ].*)?)?$",value)
    if match:
        year,month=int(match[1]),int(match[2])
        if 1<=month<=12:return f"{month:02d}/{year%100:02d}"
    normalized=normalize_publication_value(value)
    date=publication_date(normalized)
    return date.strftime("%m/%y") if date else value[:4] if re.match(r"^\d{4}\b",value) else ""


def publication_date(value):
    if not value:return None
    try:date=parsedate_to_datetime(value)
    except (ValueError,TypeError):
        try:date=datetime.fromisoformat(value.replace("Z","+00:00"))
        except (ValueError,TypeError):return None
    return date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)

def recent_question(question):
    return bool(re.search(r"\b(?:news|latest|recent|today|updates|current|this week|last week|past week|what(?:'s| is) new|new this week)\b",question,re.I))

async def retrieve_evidence(question, history=()):
    query = search_query(question, history)
    fresh=recent_question(question)
    week=bool(re.search(r"\b(?:this|last|past) week\b",question,re.I))
    if fresh and not re.search(r"https?://",query):
        query=re.sub(r"\b(?:this|last|past) week\b|\b(?:new|week|today|latest|recent|current|updates|news)\b"," ",query,flags=re.I)
        query=" ".join(query.split())+" news"
    from knowledge import route_query, science_search
    mode, term = route_query(query)
    if mode in ("pubmed","arxiv","science","oa","paper","arxiv-id") and term:
        return (await science_search(mode,term))[:4]
    if re.search(r"https?://", query):
        return await retrieve(query)
    async def bounded(coro):
        try:return await asyncio.wait_for(coro,16)
        except (asyncio.TimeoutError,aiohttp.ClientError,ValueError):return []
    if fresh:
        wiki,web=[],await bounded(retrieve(query))
    else:
        wiki,web=await asyncio.gather(bounded(wiki_evidence(expanded_query(query))),bounded(retrieve(query)))
    candidates=[source for source in wiki+web if not source.related_query and relevance(source,query)]
    if not candidates and fresh:
        alternate=broader_news_query(query)
        if alternate:
            candidates=[s for s in web if s.related_query==alternate and relevance(s,alternate)]
            if candidates:query=alternate
    if week:
        # A week request never presents undated excerpts or old Wikipedia
        # material as this week's news. Keep future-clock tolerance small.
        now=datetime.now(timezone.utc)
        candidates=[source for source in candidates if (date:=publication_date(source.published)) and -0.5<=(now-date).total_seconds()/86400<=7]
    ranked=deduplicate(candidates,query,news=fresh)[:4]
    # Open a couple of selected headline results if the public publisher is
    # reachable; don't spend a model call to resolve links or claim full text.
    if fresh:
        from knowledge import open_source
        async def open_one(source):
            try:return await asyncio.wait_for(open_source(source),8)
            except (asyncio.TimeoutError,aiohttp.ClientError,ValueError):return source
        pending=[i for i,source in enumerate(ranked) if source.snippet_only][:2]
        opened=await asyncio.gather(*(open_one(ranked[i]) for i in pending))
        for i,source in zip(pending,opened):ranked[i]=mark_related(source,ranked[i].related_query)
    return ranked
