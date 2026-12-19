"""Read-only public web retrieval with strict limits and SSRF protection."""
import asyncio
import ipaddress
import base64
import json
import re
import socket
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urljoin, urlsplit
import aiohttp
from bs4 import BeautifulSoup

UA = "wikipedia-live-telnet/2 (https://github.com/ballerburg9005/wikipedia-live-telnet)"
MAX_BYTES = 512 * 1024
MAX_RESULTS = 4

@dataclass
class Source:
    title: str
    url: str
    text: str
    links: list = field(default_factory=list)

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
                                 headers={"User-Agent": "Mozilla/5.0 (compatible; " + UA + ")", "Accept-Encoding": "identity"}, trust_env=False, cookie_jar=aiohttp.DummyCookieJar())

async def fetch(session, url, params=None):
    for _ in range(4):
        validate_url(url)
        async with session.get(url, params=params, allow_redirects=False) as response:
            params = None
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(str(response.url), response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            if response.content_type not in ("text/html", "text/plain", "application/xhtml+xml", "application/json"):
                raise ValueError("Unsupported content type")
            data = bytearray()
            async for chunk in response.content.iter_chunked(8192):
                data.extend(chunk)
                if len(data) >= MAX_BYTES:
                    break
            return data[:MAX_BYTES].decode(response.charset or "utf-8", "replace"), str(response.url)
    raise ValueError("Too many redirects")

def extract_text(html, query=""):
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    body = soup.find("article") or soup.find("main") or soup
    paragraphs = [re.sub(r"\s+", " ", p.get_text(" ", strip=True)) for p in body.find_all(["p", "h1", "h2", "h3", "li"])]
    paragraphs = [p for p in paragraphs if len(p) > 20]
    terms = set(re.findall(r"\w{3,}", query.lower()))
    if terms:
        # Select relevant paragraphs, then restore original document order.
        best = sorted(range(len(paragraphs)), key=lambda i: (-len(terms & set(re.findall(r"\w+", paragraphs[i].lower()))), i))[:12]
        paragraphs = [paragraphs[i] for i in sorted(best)]
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    return title[:150], ("\n".join(paragraphs) or body.get_text(" ", strip=True))[:4000]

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
                              snippet.get_text(" ", strip=True)[:700] if snippet else ""))
        if len(results) >= MAX_RESULTS:
            break
    return results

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
                              snippet.get_text(" ", strip=True)[:700] if snippet else ""))
        if len(results) >= MAX_RESULTS:
            break
    return results

async def retrieve(query):
    async with web_session() as session:
        urls = re.findall(r"https?://[^\s<>]+", query)
        if urls:
            results = [Source(url[:150], url.rstrip(".,)"), "") for url in urls[:MAX_RESULTS]]
        else:
            results = []
            # Secondary engine only if the first is unavailable/blocked.
            for endpoint, parse in (("https://html.duckduckgo.com/html/", parse_results), ("https://www.bing.com/search", parse_bing)):
                try:
                    html, _ = await fetch(session, endpoint, {"q": query[:300]})
                    results = await asyncio.to_thread(parse, html)
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                    continue
                if results:
                    break
        async def enrich(source):
            try:
                html, final = await fetch(session, source.url)
                title, text = await asyncio.to_thread(extract_text, html, query)
                links = await asyncio.to_thread(extract_links, html, final)
                return Source(title or source.title, final, text or source.text, links)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                return source
        return [s for s in await asyncio.gather(*(enrich(s) for s in results)) if s.text]

# Search engine inputs should be topic keywords, not the whole instruction
# sent to an assistant. In particular, "answer in one sentence" should never
# become a web search term.
QUESTION_STOP = frozenset("what when where who which why how was were is are am did does do can could would should will the a an of to for in at on by with about tell give me please answer explain year i you it they their this that these those be been have has had and or".split())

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
                   "titles":"|".join(titles), "prop":"extracts", "exintro":"1", "explaintext":"1", "exlimit":"2", "redirects":"1"})
            pages = json.loads(raw).get("query", {}).get("pages", [])
            result = [Source(p["title"] + " (Wikipedia)", "https://en.wikipedia.org/wiki/" + quote(p["title"].replace(" ","_")), p.get("extract","")[:4000])
                      for p in pages if p.get("extract")]
            return result
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError):
            return []

async def retrieve_evidence(question, history=()):
    query = search_query(question, history)
    if re.search(r"https?://", query):
        return await retrieve(query)
    # Concurrent evidence paths: a blocked web search doesn't hide Wikipedia.
    async def bounded(coro):
        try:
            return await asyncio.wait_for(coro, 12)
        except (asyncio.TimeoutError, aiohttp.ClientError, ValueError):
            return []
    wiki, web = await asyncio.gather(bounded(wiki_evidence(query)), bounded(retrieve(query)))
    terms = set(re.findall(r"\w+", query.casefold()))
    def rank(source):
        title_terms = set(re.findall(r"\w+", source.title.casefold()))
        body_terms = set(re.findall(r"\w+", source.text.casefold()))
        return 4*len(terms & title_terms) + len(terms & body_terms)
    result, seen = [], set()
    for source in sorted(wiki + web, key=rank, reverse=True):
        if source.url not in seen:
            seen.add(source.url)
            result.append(source)
    return result[:4]
