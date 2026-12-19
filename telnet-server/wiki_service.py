"""Bounded HTTPS MediaWiki API access; no synchronous I/O in the event loop."""
import asyncio
import re
from dataclasses import dataclass
import aiohttp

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
