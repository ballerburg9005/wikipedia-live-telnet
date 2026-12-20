"""Bounded HTTPS MediaWiki API access; no synchronous I/O in the event loop."""
import asyncio
import re
from dataclasses import dataclass
import aiohttp
from urllib.parse import unquote, urlsplit, urljoin, urlunsplit
from bs4 import BeautifulSoup

USER_AGENT = "wikipedia-live-telnet/2 (https://github.com/ballerburg9005/wikipedia-live-telnet)"

class WikiError(Exception):
    pass

class DisambiguationError(WikiError):
    def __init__(self, options):
        super().__init__("Ambiguous title")
        self.options = options

@dataclass
class Article:
    title: str
    content: str
    links: list

@dataclass(frozen=True)
class ArticleImage:
    section: str
    caption: str
    url: str

def article_images(html):
    """List the actual illustrated article, in reading order (not pageimages)."""
    soup=BeautifulSoup(html,"html.parser")
    root=soup.select_one(".mw-parser-output") or soup
    section="Introduction"
    out=[]
    seen=set()
    for node in root.find_all(["h2","h3","h4","img"]):
        if node.name!="img":
            section=re.sub(r"\s*\[edit\]$","",node.get_text(" ",strip=True)) or section
            continue
        if any(parent.get("class") and any(c in {"navbox","metadata","ambox","sidebar","sistersitebox","mw-editsection","flagicon","infobox-above","noprint"} for c in parent.get("class",[])) for parent in node.parents if parent is not root):
            continue
        url=urljoin("https://upload.wikimedia.org",node.get("src") or "")
        parsed=urlsplit(url)
        if parsed.scheme!="https" or parsed.hostname not in ("upload.wikimedia.org","thumb.wikimedia.org") or not parsed.path.startswith("/wikipedia/"):
            continue
        url=urlunsplit((parsed.scheme,parsed.netloc,parsed.path,"",""))
        if not re.search(r"\.(?:jpeg|jpg|png|gif|webp)$",parsed.path,re.I):
            continue
        try:
            if int(node.get("width",100))<75 or int(node.get("height",100))<50:continue
        except (ValueError,TypeError):pass
        file_name=unquote(parsed.path.rsplit("/",1)[-1])
        file_name=re.sub(r"^\d+px-","",file_name)
        ident=re.sub(r"^.*?/(?:thumb/)?([0-9a-f]/[0-9a-f]{2}/[^/]+)(?:/.*)?$",r"\1",parsed.path)
        if ident in seen:continue
        seen.add(ident)
        figure=node.find_parent("figure") or node.find_parent(class_="gallerybox") or node.find_parent(class_="tsingle") or node.find_parent(class_="thumb")
        caption=figure.select_one("figcaption,.thumbcaption,.gallerytext") if figure else None
        label=(caption.get_text(" ",strip=True) if caption else "") or node.get("alt") or file_name
        label=re.sub(r"\s+"," ",label).strip()
        out.append(ArticleImage(section,label[:180],url))
        if len(out)>=100:break
    return out

class WikiService:
    def __init__(self, language="en", session_factory=aiohttp.ClientSession):
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,19}", language):
            raise ValueError("Invalid Wikipedia language code")
        self.url = f"https://{language}.wikipedia.org/w/api.php"
        self.session_factory = session_factory

    async def _query(self, session, **params):
        try:
            async with session.get(self.url, params={"format": "json", "formatversion": 2, "action": "query", **params}) as response:
                response.raise_for_status()
                # API failures become readable terminal errors instead of an
                # exception leaving the session stuck at Searching.
                result = await response.json()
                if "error" in result:
                    raise WikiError(result["error"].get("info", "Wikipedia API error"))
                return result
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            raise WikiError("Wikipedia temporarily unavailable. Please try again.") from exc

    def _session(self):
        return self.session_factory(timeout=aiohttp.ClientTimeout(total=12), headers={"User-Agent": USER_AGENT})

    async def search(self, query):
        async with self._session() as session:
            result = await self._query(session, list="search", srsearch=query[:300], srlimit=10)
            return [item["title"] for item in result.get("query", {}).get("search", [])]

    async def random(self):
        async with self._session() as session:
            result=await self._query(session,list="random",rnnamespace=0,rnlimit=1)
            return [item["title"] for item in result.get("query",{}).get("random",[]) if item.get("title")]

    async def images(self, title):
        async with self._session() as session:
            data=await self._query(session,action="parse",page=title,redirects=1,prop="text",disableeditsection=1,disablelimitreport=1)
            html=data.get("parse",{}).get("text","")
            if isinstance(html,dict):html=html.get("*","")
            return article_images(html[:3_000_000])

    async def image(self, title):
        async with self._session() as session:
            data=await self._query(session,titles=title,redirects=1,prop="pageimages",pithumbsize=320,pilicense="free")
            pages=data.get("query",{}).get("pages",[])
            return pages[0].get("thumbnail",{}).get("source","") if pages else ""

    async def page(self, title):
        async with self._session() as session:
            initial = await self._query(session, titles=title, redirects=1, prop="extracts|links|pageprops", explaintext=1,
                                        exsectionformat="wiki", plnamespace=0, pllimit="max")
            pages = initial.get("query", {}).get("pages", [])
            if not pages or pages[0].get("missing"):
                raise WikiError("Article not found.")
            page = pages[0]
            links = [item["title"] for item in page.get("links", [])]
            # Bound enormous articles and link-heavy pages, while retaining
            # the first several batches of normal articles.
            continuation = initial.get("continue", {})
            for _ in range(4):
                if not continuation:
                    break
                result = await self._query(session, titles=page["title"], prop="links", plnamespace=0, pllimit="max",
                                           **{k:v for k,v in continuation.items() if k in ("continue", "plcontinue")})
                links.extend(item["title"] for p in result.get("query", {}).get("pages", []) for item in p.get("links", []))
                continuation = result.get("continue", {})
            if "disambiguation" in page.get("pageprops", {}) and links:
                raise DisambiguationError(links)
            return Article(page["title"], page.get("extract", "")[:400000], list(dict.fromkeys(links)))
