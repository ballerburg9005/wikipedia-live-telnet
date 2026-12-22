"""Direct public literature and publisher-feed services (no model/key needed)."""
import asyncio
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, parse_qs, quote, urljoin, unquote
from dataclasses import replace
from bs4 import BeautifulSoup
import aiohttp
from retrieval import Source, fetch, web_session, validate_url, parse_feed, extract_text, extract_published, extract_links, generic_page, parse_results, parse_bing, parse_lite, feed_content

EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/"
ARXIV = "https://export.arxiv.org/api/query"
CROSSREF = "https://api.crossref.org/works"
NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
_rate_locks = {}
_last_request = {}

async def paced(service, delay):
    # Keep public index access within provider rate guidelines per process.
    lock = _rate_locks.setdefault(service, asyncio.Lock())
    async with lock:
        wait = delay - (time.monotonic() - _last_request.get(service, 0))
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request[service] = time.monotonic()
MAX_PAPERS = 12
FEEDS = [
    ("ScienceDaily - Science news", "https://www.sciencedaily.com/rss/top/science.xml"),
    ("Quanta - Math, physics and biology", "https://www.quantamagazine.org/feed/"),
    ("Nature - Research and news", "https://www.nature.com/nature.rss"),
    ("BBC - Science and environment", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
    ("NASA - News releases", "https://www.nasa.gov/news-release/feed/"),
    ("arXiv - Artificial intelligence", "https://rss.arxiv.org/rss/cs.AI"),
    ("LifeArchitect - ASI monitor", "https://lifearchitect.ai/asi/"),
    ("LifeArchitect - Updates", "https://lifearchitect.ai/feed/"),
    ("METR - Research updates", "https://metr.org/feed.xml"),
    ("Singularity Index - AI impact indicators", "https://singularity-index.org/"),
    ("Hacker News", "https://news.ycombinator.com/rss"),
    ("Reclaim The Net", "https://reclaimthenet.org/feed"),
    ("EarthSky", "https://earthsky.org/feed/"),
    ("Steve Hsu - Information Processing", "https://stevehsu.substack.com/feed"),
]

def plain(raw, limit=6000):
    raw = str(raw or "")
    if "<" in raw:
        raw = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", raw).strip()[:limit]

def valid_link(label, url):
    try:
        validate_url(url)
        return (label, url)
    except (ValueError, TypeError):
        return None

def route_query(query):
    """Recognize native databases and explicitly supported public record URLs."""
    q = query.strip()
    from hn_station import hn_url
    if m:=re.fullmatch(r":hn(?:\s+(.*))?",q,re.I):
        return "hn",(m[1] or "").strip()
    if target:=hn_url(q):
        return "hn",target
    if q.casefold().rstrip("/")=="news.ycombinator.com":
        return "hn",""
    from singularity import is_dashboard
    if q.casefold().rstrip("/")=="singularity-index.org" or is_dashboard(q):
        return "singularity",""
    m=re.fullmatch(r":(?:index|singularity)(?:\s+(.*))?",q,re.I)
    if m:return "singularity",(m[1] or "").strip()
    if q.lower().startswith(":feed ") and is_dashboard(q.partition(" ")[2].strip()):
        return "singularity",""
    m = re.match(r"^:(pubmed|papers|science|arxiv|paper|feed|news|pdf|doi|oa)(?:\s+(.*))?$", q, re.I)
    if m:
        mode = m[1].lower()
        term=(m[2] or "").strip()
        if mode in ("oa","paper") and normalize_doi(term):
            return "doi",normalize_doi(term)
        return ("science" if mode == "papers" else mode,term)
    if normalize_doi(q):
        return "doi",normalize_doi(q)
    if q.startswith(("https://", "http://")):
        try:
            p = urlsplit(q)
            host = p.hostname or ""
        except ValueError:
            return None,q
        if p.path.lower().endswith(".pdf") or (host == "arxiv.org" and p.path.startswith("/pdf/")):
            return "pdf", q
        if host == "doi.org" and p.path.startswith("/10."):
            return "doi", p.path[1:]
        if host == "pubmed.ncbi.nlm.nih.gov":
            if re.fullmatch(r"/\d{1,10}/?", p.path):
                return "paper", p.path.strip("/")
            if p.path in ("", "/") and parse_qs(p.query).get("term"):
                return "pubmed", parse_qs(p.query)["term"][0]
        if host in ("pmc.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "www.ebi.ac.uk", "europepmc.org", "www.europepmc.org"):
            m = re.search(r"/(PMC\d{1,12})(?:/fullTextXML|/|$)", p.path, re.I)
            if m:
                return "fulltext", m[1].upper()
        if host == "arxiv.org" and p.path.startswith("/abs/"):
            return "arxiv-id", p.path[5:]
        return None, q
    m = re.match(r"^(pubmed|arxiv)\b\s*(.*?)$|^(.*?)\s+\b(pubmed|arxiv)$", q, re.I)
    if m:
        return ((m[1] or m[4]).lower(), (m[2] if m[1] else m[3]).strip())
    return None, q

def epmc_source(item):
    pmid, pmcid = str(item.get("pmid") or ""), str(item.get("pmcid") or "")
    identifier, src = str(item.get("id") or ""), str(item.get("source") or "")
    if pmid.isdigit():
        url = "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/"
    elif re.fullmatch(r"PMC\d+", pmcid):
        url = "https://europepmc.org/articles/" + pmcid
    elif re.fullmatch(r"[A-Za-z0-9_.-]+", identifier) and re.fullmatch(r"[A-Za-z]+", src):
        url = "https://europepmc.org/article/" + src + "/" + identifier
    else:
        return None
    title = plain(item.get("title"), 300)
    if not title:
        return None
    date = str(item.get("firstPublicationDate") or item.get("pubYear") or "")
    authors = plain(item.get("authorString"), 600)
    journal = plain((item.get("journalInfo") or {}).get("journal", {}).get("title") or item.get("journalTitle"), 200)
    doi = str(item.get("doi") or "")
    abstract = plain(item.get("abstractText"), 10000)
    text = "\n".join(x for x in (
        "Authors: " + authors if authors else "", "Journal: " + journal if journal else "",
        "Published: " + date if date else "", "PMID: " + pmid if pmid else "",
        "PMCID: " + pmcid if pmcid else "", "DOI: " + doi if doi else "",
        "Publication type: " + ", ".join(item.get("pubTypeList", {}).get("pubType", [])) if item.get("pubTypeList") else "",
        "Open access: " + ("yes" if item.get("isOpenAccess") == "Y" else "not confirmed"),
        "", "Abstract (as indexed):", abstract or "No abstract in the index."
    ) if x is not None)
    links = []
    if re.fullmatch(r"PMC\d+", pmcid) and item.get("isOpenAccess") == "Y":
        links.append(("Read open-access full text (PMC)", EPMC + pmcid + "/fullTextXML"))
    if doi and len(doi) <= 300:
        links.append(("Publisher / DOI", "https://doi.org/" + quote(doi, safe="/.:()-_")))
        links.append(("Look for openly available copies", ":doi " + doi))
    for entry in (item.get("fullTextUrlList") or {}).get("fullTextUrl", [])[:6]:
        target = entry.get("url", "")
        if target and not any(target == v for _, v in links):
            link = valid_link("Full text: " + plain(entry.get("site") or entry.get("documentStyle") or "publisher", 80), target)
            if link:
                if str(entry.get("documentStyle", "")).lower()=="pdf":
                    link=(link[0]+" (PDF text)",":pdf "+link[1])
                links.append(link)
    return Source(title, url, text, links, published=date, kind="paper")

def parse_pubmed(raw):
    """Parse NCBI XML without loading an external DTD; keep completed records."""
    if re.search(r"<!ENTITY",raw,re.I):
        return []
    result=[]
    parser=ET.XMLPullParser(events=("end",))
    def text(node,path):
        x=node.find(path)
        return "".join(x.itertext()).strip() if x is not None else ""
    try:
        for offset in range(0,len(raw),8192):
            parser.feed(raw[offset:offset+8192])
            for _,node in parser.read_events():
                if node.tag != "PubmedArticle":
                    continue
                citation=node.find("MedlineCitation")
                if citation is None:
                    continue
                art=citation.find("Article")
                if art is None:
                    continue
                ids={x.attrib.get("IdType"):x.text or "" for x in node.findall(".//PubmedData/ArticleIdList/ArticleId")}
                pid=text(citation,"PMID")
                pmcid=ids.get("pmc","")
                if not pid.isdigit():
                    continue
                authors=[]
                for author in art.findall("AuthorList/Author")[:30]:
                    name=" ".join(x for x in (text(author,"ForeName"),text(author,"LastName")) if x)
                    authors.append(name or text(author,"CollectiveName"))
                date=art.find("ArticleDate[@DateType='Electronic']")
                if date is None:date=node.find("PubmedData/History/PubMedPubDate[@PubStatus='epublish']")
                if date is None:date=art.find("Journal/JournalIssue/PubDate")
                date_text=" ".join(x for x in (text(date,"Year"),text(date,"Month"),text(date,"Day"),text(date,"MedlineDate")) if x) if date is not None else ""
                paragraphs=[]
                for para in art.findall("Abstract/AbstractText"):
                    label=para.get("Label","")
                    paragraphs.append((label+": " if label else "")+"".join(para.itertext()))
                item={"title":text(art,"ArticleTitle"),"pmid":pid,"pmcid":pmcid,"doi":ids.get("doi",""),
                      "authorString":", ".join(x for x in authors if x),"journalTitle":text(art,"Journal/Title"),
                      "firstPublicationDate":date_text,"abstractText":" ".join(paragraphs),
                      "pubTypeList":{"pubType":[p.text or "" for p in art.findall("PublicationTypeList/PublicationType")]}}
                source=epmc_source(item)
                if source:
                    source.text="Indexed by PubMed (NCBI).\n"+source.text
                    if re.fullmatch(r"PMC\d+",pmcid):
                        source.links.insert(0,("Read open-access full text (PMC, if available)",EPMC+pmcid+"/fullTextXML"))
                    result.append(source)
                node.clear()
                if len(result)>=MAX_PAPERS:
                    return result
    except ET.ParseError:
        pass
    return result

async def ncbi_search(session,query,identifier=False):
    if identifier:
        ids=[query] if query.isdigit() else []
    else:
        await paced("ncbi",.4)
        raw,_=await fetch(session,NCBI+"esearch.fcgi",{"db":"pubmed","term":query[:300],"retmode":"json","retmax":str(MAX_PAPERS),"tool":"wikipedia-live-telnet"})
        result=json.loads(raw).get("esearchresult")
        if not isinstance(result,dict) or "idlist" not in result:
            raise ValueError("Invalid PubMed response")
        ids=[str(x) for x in result["idlist"][:MAX_PAPERS] if str(x).isdigit()]
    if not ids:
        return []
    await paced("ncbi",.4)
    raw,_=await fetch(session,NCBI+"efetch.fcgi",{"db":"pubmed","id":",".join(ids),"retmode":"xml","tool":"wikipedia-live-telnet"})
    records=parse_pubmed(raw)
    if ids and not records:
        raise ValueError("PubMed records could not be parsed")
    return records

async def epmc_search(session, query, med=False, limit=MAX_PAPERS):
    if not query.strip():
        return []
    # API handles phrase/boolean search. Restrict the database independently
    # of user syntax; never substitute a general web search for PubMed.
    raw, _ = await fetch(session, EPMC+"search", {
        "query": ("SRC:MED AND (" + query[:300] + ")") if med else query[:300],
        "format": "json", "resultType": "core", "pageSize": str(min(limit, MAX_PAPERS)),
    })
    data = json.loads(raw)
    return [s for x in data.get("resultList", {}).get("result", [])[:limit] if (s := epmc_source(x))]

def parse_arxiv(raw):
    if re.search(r"<!DOCTYPE|<!ENTITY", raw, re.I):
        return []
    root = ET.fromstring(raw)
    ns = {"a":"http://www.w3.org/2005/Atom"}
    result = []
    for entry in root.findall("a:entry", ns)[:MAX_PAPERS]:
        title = plain(entry.findtext("a:title", "", ns), 300)
        url = entry.findtext("a:id", "", ns).replace("http://arxiv.org/", "https://arxiv.org/")
        if not title or not valid_link("", url) or urlsplit(url).hostname != "arxiv.org" or not urlsplit(url).path.startswith("/abs/"):
            continue
        authors = ", ".join(plain(a.findtext("a:name", "", ns), 100) for a in entry.findall("a:author",ns)[:20])
        date = entry.findtext("a:published", "", ns)[:10]
        abstract = plain(entry.findtext("a:summary","",ns), 10000)
        categories = ", ".join(x.attrib.get("term","") for x in entry.findall("a:category",ns)[:8])
        result.append(Source(title,url,f"arXiv preprint (not necessarily peer reviewed)\nAuthors: {authors}\nPublished: {date}\nSubjects: {categories}\n\nAbstract:\n{abstract}",[("Read arXiv HTML if available",url.replace("/abs/","/html/",1)),("Read arXiv PDF as text",url.replace("/abs/","/pdf/",1))],published=date,kind="paper"))
    return result

async def arxiv_search(session, query, identifier=False, limit=6):
    params = {"max_results":str(limit), "start":"0"}
    if identifier:
        if not re.fullmatch(r"(?:[\w.-]+/)?\d{4,7}(?:\.\d+)?(?:v\d+)?", query):
            return []
        params["id_list"] = query
    else:
        # Literal words/phrase, not raw query syntax.
        params["search_query"] = 'all:"' + query[:260].replace('"'," ").strip() + '"'
    await paced("arxiv",3.0)
    raw, _ = await fetch(session, ARXIV, params)
    return parse_arxiv(raw)

async def crossref_search(session, query, limit=5):
    raw,_ = await fetch(session,CROSSREF,{"query.bibliographic":query[:300],"rows":str(limit),"select":"DOI,title,abstract,URL,author,published,container-title,type"})
    result=[]
    for x in json.loads(raw).get("message",{}).get("items",[])[:limit]:
        title=plain((x.get("title") or [""])[0],300)
        url=x.get("URL") or ""
        if not title or not valid_link("",url):
            continue
        authors=", ".join(plain((a.get("given") or "")+" "+(a.get("family") or ""),100) for a in x.get("author",[])[:15])
        journal=plain((x.get("container-title") or [""])[0],200)
        date="-".join(map(str,(x.get("published",{}).get("date-parts") or [[]])[0]))
        abst=plain(x.get("abstract"),10000)
        body=f"Crossref indexed publication ({x.get('type','unknown type')})\nAuthors: {authors}\nJournal: {journal}\nPublished: {date}\nDOI: {x.get('DOI','')}\n\nAbstract:\n{abst or 'No abstract in Crossref; follow the DOI for the publisher record.'}"
        result.append(Source(title,url,body,[("Open publisher / DOI",url),("Look for openly available copies",":doi "+str(x.get("DOI","")))],published=date,kind="paper"))
    return result

async def openalex_search(session,query,limit=6):
    params={"search":query[:260],"filter":"is_oa:true","per-page":str(limit),
            "select":"id,doi,title,publication_year,best_oa_location,open_access"}
    if os.environ.get("OPENALEX_API_KEY"):params["api_key"]=os.environ["OPENALEX_API_KEY"]
    raw,_=await fetch(session,"https://api.openalex.org/works",params)
    out=[]
    for item in (json.loads(raw).get("results") or [])[:limit]:
        if not (item.get("open_access") or {}).get("is_oa"):continue
        title=plain(item.get("title"),300);url=item.get("doi") or item.get("id")
        if not title or not valid_link("",url):continue
        loc=item.get("best_oa_location") or {};links=[]
        if loc.get("is_oa"):
            for label,key in (("Read open PDF","pdf_url"),("Open repository","landing_page_url")):
                u=loc.get(key)
                if valid_link(label,u) and urlsplit(u).hostname!="doi.org":
                    links.append((label,":pdf "+u if key=="pdf_url" else u))
        doi=normalize_doi(item.get("doi") or "")
        if doi:links.append(("Find all open copies",":doi "+doi))
        if not links:continue
        date=str(item.get("publication_year") or "")
        out.append(Source(title,url,"OpenAlex open access index.\nPublished: "+date+"\nDOI: "+doi+"\nSelect an available copy.",links,published=date,kind="paper"))
    return out

async def science_search(mode, query):
    async def bounded(coro):
        try:
            return await asyncio.wait_for(coro, 10)
        except (ValueError, ET.ParseError, aiohttp.ClientError, asyncio.TimeoutError, TypeError, KeyError):
            return []
    async with web_session() as session:
        if mode=="paper":
            if re.fullmatch(r"\d{1,10}",query):
                try:
                    return await asyncio.wait_for(ncbi_search(session,query,identifier=True),10)
                except (ValueError,ET.ParseError,aiohttp.ClientError,asyncio.TimeoutError):
                    return await bounded(epmc_search(session,"EXT_ID:"+query,med=True,limit=1))
            if re.fullmatch(r"PMC\d{1,12}",query,re.I):
                return await bounded(epmc_search(session,"PMCID:"+query.upper(),limit=1))
            return await bounded(arxiv_search(session,query,identifier=True,limit=1))
        if mode=="arxiv-id":
            return await bounded(arxiv_search(session,query,identifier=True,limit=1))
        if mode=="pubmed":
            try:
                return await asyncio.wait_for(ncbi_search(session,query),16)
            except (ValueError,ET.ParseError,aiohttp.ClientError,asyncio.TimeoutError,TypeError,KeyError):
                result=await bounded(epmc_search(session,query,med=True))
                for source in result:
                    source.text="PubMed API unavailable; Europe PMC indexed-record fallback.\n"+source.text
                return result
        if mode=="arxiv":
            return await bounded(arxiv_search(session,query))
        # Multi-index science search, interleave to expose diverse sources.
        if mode=="oa":
            groups=await asyncio.gather(bounded(epmc_search(session,"OPEN_ACCESS:Y AND ("+query[:260]+")",limit=6)),
                bounded(arxiv_search(session,query,limit=5)),bounded(openalex_search(session,query,limit=6)))
        else:
            groups=await asyncio.gather(bounded(epmc_search(session,query,limit=6)),bounded(arxiv_search(session,query,limit=5)),bounded(crossref_search(session,query,limit=5)))
        result, seen = [], set()
        for i in range(max(map(len,groups),default=0)):
            for group in groups:
                if i<len(group):
                    s=group[i]
                    key=re.sub(r"\W+"," ",s.title.casefold()).strip()
                    if key not in seen:
                        seen.add(key)
                        result.append(s)
        return result[:MAX_PAPERS]

def paper_pmcid(source):
    if source.kind!="paper":return ""
    match=re.search(r"\bPMC\d{1,12}\b",source.url,re.I)
    if not match:match=re.search(r"^PMCID:\s*(PMC\d{1,12})\b",source.text,re.I|re.M)
    return (re.search(r"PMC\d+",match[0],re.I)[0].upper() if match else "")

def pmc_figure_links(raw,base):
    """Only article figures, not logos, navigation or tracking images."""
    soup=BeautifulSoup(raw,"html.parser")
    result=[];seen=set()
    for fig in soup.select("figure, .fig, .fig-section")[:60]:
        img=fig.find("img")
        if not img:continue
        src=img.get("data-src") or img.get("src")
        if not src or src.startswith("data:"):continue
        url=urljoin(base,src)
        try:validate_url(url)
        except (ValueError,TypeError):continue
        if url in seen or urlsplit(url).path.lower().endswith(".svg"):continue
        caption=fig.find("figcaption") or fig.select_one(".caption")
        label=plain(caption.get_text(" ",strip=True) if caption else img.get("alt") or "Figure "+str(len(result)+1),180)
        seen.add(url);result.append((label,url))
        if len(result)>=24:break
    return result

async def pmc_figures(pmcid):
    if not re.fullmatch(r"PMC\d{1,12}",pmcid):return []
    try:
        async with web_session() as session:
            raw,final=await fetch(session,"https://pmc.ncbi.nlm.nih.gov/articles/"+pmcid+"/")
        return pmc_figure_links(raw,final)
    except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):return []

async def open_fulltext(pmcid):
    if not re.fullmatch(r"PMC\d{1,12}",pmcid,re.I):
        return []
    pmcid=pmcid.upper()
    public_url="https://pmc.ncbi.nlm.nih.gov/articles/"+pmcid+"/"
    endpoint="https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/"
    # PMC's official OAI full-text service is independently accessible from
    # the Europe PMC index, which can time out. No paywall workarounds.
    attempts=[
        (endpoint,{"verb":"GetRecord","identifier":"oai:pubmedcentral.nih.gov:"+pmcid[3:],"metadataPrefix":"pmc"}),
        (EPMC+pmcid+"/fullTextXML",None),
    ]
    async with web_session() as session:
        for url,params in attempts:
            try:
                if url==endpoint:
                    await paced("pmc-oai",.4)
                raw,_=await fetch(session,url,params)
                soup=BeautifulSoup(raw,"html.parser")
                article=soup.find("article")
                body=article.find("body") if article else soup.find("body")
                if not body:
                    continue
                title=plain(soup.find("article-title").get_text(" ",strip=True) if soup.find("article-title") else pmcid,300)
                rows=[]
                for node in body.find_all(["title","p","caption"]):
                    if node.find_parent(["p","caption"]) is not None:
                        continue
                    value=plain(node.get_text(" ",strip=True),6000)
                    if value:
                        rows.append(("== "+value+" ==") if node.name=="title" else value)
                text="\n\n".join(rows)
                if not text:
                    continue
                license_node=soup.find("license")
                license_text=plain(license_node.get_text(" ",strip=True),500) if license_node else "See PMC record for license."
                links=[]
                for node in soup.find_all("article-id"):
                    if node.get("pub-id-type")=="pmid" and node.get_text(strip=True).isdigit():
                        links.append(("PubMed abstract", "https://pubmed.ncbi.nlm.nih.gov/"+node.get_text(strip=True)+"/"))
                    elif node.get("pub-id-type")=="doi":
                        value=node.get_text(strip=True)
                        if value:
                            links.append(("Publisher / DOI","https://doi.org/"+quote(value,safe="/.:()-_")))
                return [Source(title,public_url,"Open-access PMC article text (bounded to 24,000 characters; references omitted).\nLicense: "+license_text+"\n\n"+text[:24000],links,kind="paper")]
            except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):
                continue
    return []

def parse_life_posts(raw):
    """LifeArchitect publishes a public WP REST index; RSS may return 403."""
    result=[]
    try:rows=json.loads(raw)
    except (ValueError,TypeError):return []
    if not isinstance(rows,list):return []
    for row in rows[:25]:
        if not isinstance(row,dict):continue
        url=row.get("link","")
        if not isinstance(url,str):continue
        if urlsplit(url).hostname!="lifearchitect.ai" or not valid_link("",url):continue
        title=plain((row.get("title") or {}).get("rendered"),300)
        if not title:continue
        body=plain((row.get("content") or {}).get("rendered"),18000)
        desc=plain((row.get("excerpt") or {}).get("rendered"),1500)
        date=str(row.get("date_gmt") or "")[:19]
        if date:date+="Z"
        result.append(Source(title,url,desc or title,[("Open source URL",url)],published=date,snippet_only=True,publisher="LifeArchitect",publisher_url="https://lifearchitect.ai/",kind="feed",feed_body=body))
    return result

async def read_feed(url):
    try:
        validate_url(url)
        async with web_session() as session:
            if urlsplit(url).hostname=="lifearchitect.ai" and urlsplit(url).path.rstrip("/") =="/feed":
                raw,_=await fetch(session,"https://lifearchitect.ai/wp-json/wp/v2/posts",{"per_page":"20","_fields":"title,link,date_gmt,excerpt,content"})
                return parse_life_posts(raw)
            data,final=await fetch(session,url)
            items=parse_feed(data,base=final,limit=40)
            if items:return items
            # A user can supply a publisher homepage rather than knowing its
            # RSS URL. Only advertised public feed links are followed.
            soup=BeautifulSoup(data,"html.parser")
            urls=[]
            for tag in soup.select('link[rel="alternate"][href]')[:20]:
                if not any(t in tag.get("type","").lower() for t in ("rss","atom","feed+json")):continue
                target=urljoin(final,tag["href"])
                try:validate_url(target)
                except (ValueError,TypeError):continue
                if target not in urls:urls.append(target)
            async def load(target):
                try:
                    raw,base=await fetch(session,target)
                    return parse_feed(raw,base,limit=30)
                except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):return []
            groups=await asyncio.gather(*(load(x) for x in urls[:3]))
            seen=set()
            return [x for group in groups for x in group if not (x.url in seen or seen.add(x.url))][:40]
    except (ValueError,aiohttp.ClientError,asyncio.TimeoutError,TypeError):
        return []

TITLE_STOP = set("a an the and of to for in on at is has have with says said by from new about after before as its it that this how news reports report ceo".split())

def title_words(title):
    title=re.split(r"\s+[–—-]\s+[^–—-]+$",title)[0]
    return set(re.findall(r"[\w]{2,}",title.casefold()))-TITLE_STOP

def title_match(target, other):
    a,b=title_words(target),title_words(other)
    intersection=a & b
    # Require enough shared distinctive words, not merely publisher/topic.
    return bool(a and b) and len(intersection)>=min(3,len(a)) and len(intersection)/max(1,len(a))>=0.50 and len(intersection)/max(1,len(b))>=0.35

def headline_query(title):
    title=re.split(r"\s+[–—-]\s+[^–—-]+$",title)[0]
    words=re.findall(r"[\w-]{2,}",title)
    return " ".join(w for w in words if w.casefold() not in TITLE_STOP)[:180]

async def article_page(session, item, original_title=None):
    """Only public article HTML. Do not treat consent/login/JS shells as text."""
    try:
        from retrieval import public_wiki_page
        try:native=await asyncio.wait_for(public_wiki_page(session,item),4)
        except (ValueError,aiohttp.ClientError,asyncio.TimeoutError,TypeError):native=None
        if native:return native
        raw,final=await fetch(session,item.url)
        title,body=await asyncio.to_thread(extract_text,raw,"",18000)
        from retrieval import section_url
        if (section_url(final) and (original_title or item.kind=="feed")) or generic_page(final,title,body) or urlsplit(final).hostname=="news.google.com" or len(body)<(220 if original_title else 40) or body.strip().casefold()==title.strip().casefold():
            return None
        if original_title:
            # Search results may redirect to a homepage, generic login or
            # another article even on the same host. Require a matching title
            # or article text before labeling the page as the original.
            if not title_match(original_title,title or item.title):
                if urlsplit(final).path.rstrip("/") in ("","/login","/subscribe","/search") or not title_match(original_title,body[:220]):
                    return None
        if re.search(r"^(?:access denied|just a moment|checking your browser|enable javascript|subscribe to continue)",body,re.I):
            return None
        links=await asyncio.to_thread(extract_links,raw,final)
        links=[(l,u) for l,u in item.links if u!=final]+[(l,u) for l,u in links if u!=final and all(u!=old for _,old in item.links)]
        from media_station import image_links
        images=list(item.images)+[(l,u) for l,u in await asyncio.to_thread(image_links,raw,final) if all(u!=old for _,old in item.images)]
        return replace(item,title=title or item.title,url=final,text=body,links=links,images=images,published=await asyncio.to_thread(extract_published,raw) or item.published,snippet_only=False,opened=True)
    except (ValueError, aiohttp.ClientError, asyncio.TimeoutError):
        return None

def feed_text(item):
    return replace(item,links=[("Open publisher URL",item.url)]+[(l,u) for l,u in item.links if u!=item.url],text="Publisher-provided feed text (may be an excerpt):\n\n"+(item.feed_body or item.text or "Publisher feed supplies a picture."),
                   snippet_only=False,opened=True)

async def open_source(source):
    """Lazy publisher resolution with explicit alternate-coverage fallback."""
    if source.opened or source.kind=="paper" or not source.snippet_only:
        return source
    from hn_station import thread_url,discussion_link,read_hn
    origin=source
    if thread_url(origin.url):
        records=await read_hn(origin.url)
        if records:return records[0]
        return replace(origin,opened=True,text="Hacker News discussion unavailable. Try the source URL again later.\n\n"+origin.text)
    source=replace(source,opened=True)
    async with web_session() as session:
        # Try the real source first, including ordinary public redirects.
        discussion=discussion_link(origin)
        result=await article_page(session,origin,None if discussion else origin.title)
        if result:
            return result
        # A submitted HN URL may be blocked or have a different title
        # from the real article. Preserve the actual discussion rather
        # than inventing alternate coverage of the submitted headline.
        if discussion:
            records=await read_hn(discussion)
            if records:
                thread=records[0]
                thread.text="Linked publisher page unavailable. Hacker News discussion follows.\n\n"+thread.text
                if not any(u==origin.url for _,u in thread.links):
                    thread.links.insert(0,("Open linked article",origin.url))
                return thread
        source.links=[("Open original URL",origin.url)]+[(l,u) for l,u in source.links if u!=origin.url]
        from retrieval import section_url,section_candidates
        if section_url(origin.url):
            try:
                raw,final=await asyncio.wait_for(fetch(session,origin.url),5)
                entries=await asyncio.to_thread(section_candidates,raw,final,headline_query(origin.title))
                if not entries:
                    entries=[Source(label,url,"",snippet_only=True) for label,url in extract_links(raw,final) if not section_url(url)]
                source.links.extend((entry.title,entry.url) for entry in entries[:12])
            except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):pass
            source.title="Publisher index: "+origin.title
            source.text="This URL is a publisher index, not an article. Enter opens available links.\n\n"+origin.text
            source.published="";source.kind="web"
            return source
        # Direct feed/publisher links first. Do not attempt to bypass a
        # Google consent wall; use publisher-native discovery instead.
        if len(origin.feed_body)>200 or origin.images:
            return feed_text(origin)
        # Native RSS, HN, and ordinary web search excerpts can also have
        # broken publisher links; use the same bounded alternate discovery.
        if not origin.publisher_url and urlsplit(origin.url).hostname!="news.google.com":
            p=urlsplit(origin.url)
            origin=replace(origin,publisher_url=f"{p.scheme}://{p.netloc}/")
        async def publisher_feed():
            try:
                validate_url(origin.publisher_url)
                root,final=await asyncio.wait_for(fetch(session,origin.publisher_url),4)
                soup=BeautifulSoup(root,"html.parser")
                feeds=[urljoin(final,x.get("href","")) for x in soup.select('link[rel="alternate"][type*="rss"],link[rel="alternate"][type*="atom"]')][:3]
                feeds += [urljoin(origin.publisher_url,"/feed/")]
                targets=[]
                for a in soup.select("a[href]")[:500]:
                    title=a.get_text(" ",strip=True)
                    if title_match(origin.title,title):
                        targets.append(Source(title,urljoin(final,a["href"]),"",snippet_only=True,kind="feed"))
                async def load(url):
                    try:
                        raw,final=await asyncio.wait_for(fetch(session,url),4)
                        return [s for s in parse_feed(raw,base=final,limit=40) if title_match(origin.title,s.title)]
                    except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):
                        return []
                for group in await asyncio.gather(*(load(u) for u in dict.fromkeys(feeds))):
                    targets.extend(group)
                return targets
            except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):
                return []
        async def alternate_news(compact=False):
            try:
                q=headline_query(origin.title)
                params={"q":q,"format":"rss"}
                if compact:
                    words=q.split()
                    # Keep the named subject and last distinct topic; a second
                    # short query avoids over-constrained engine matching.
                    params["q"]=" ".join(words[:4]+words[-1:]) if len(words)>5 else q
                else:
                    params.update({"setlang":"en-US","cc":"US"})
                raw,_=await fetch(session,"https://www.bing.com/news/search",params)
                return [s for s in parse_feed(raw,limit=16) if title_match(origin.title,s.title) and urlsplit(s.url).hostname!="news.google.com"]
            except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):
                return []
        # Independent public publisher feed and direct-link news index.
        async def search_publisher(endpoint,parser):
            try:
                host=urlsplit(origin.publisher_url).hostname or ""
                q=headline_query(origin.title)
                q=("site:"+host+" " if host else "")+q
                raw,_=await fetch(session,endpoint,{"q":q})
                return [s for s in parser(raw) if title_match(origin.title,s.title)]
            except (ValueError,aiohttp.ClientError,asyncio.TimeoutError): return []
        native, alternates, compact, web, lite, bing=await asyncio.gather(publisher_feed(),alternate_news(),alternate_news(True),
            search_publisher("https://html.duckduckgo.com/html/",parse_results),
            search_publisher("https://lite.duckduckgo.com/lite/",parse_lite),
            search_publisher("https://www.bing.com/search",parse_bing))
        publisher_host=urlsplit(origin.publisher_url).hostname or ""
        linked=[Source(label,url,"",kind="feed",snippet_only=True) for label,url in origin.links
                if url!=origin.url and title_match(origin.title,label) and valid_link(label,url)]
        candidates=linked + native + web + lite + bing + alternates + compact
        seen=set()
        candidates=[s for s in candidates if not (s.url in seen or seen.add(s.url))]
        def original_publisher(s):
            host=urlsplit(s.url).hostname or ""
            return bool(publisher_host) and (host.removeprefix("www.") == publisher_host.removeprefix("www."))
        candidates.sort(key=lambda s:(not original_publisher(s),-len(title_words(origin.title)&title_words(s.title))))
        results=await asyncio.gather(*(article_page(session,s,origin.title) for s in candidates[:6]))
        for item,page in zip(candidates[:6],results):
            if page is None and item.feed_body and len(item.feed_body)>200:
                page=feed_text(item)
            if page:
                if not original_publisher(item):
                    page.text="Original publisher unavailable. Related coverage (not the original article; it may be older or partial):\n\n"+page.text
                page.links=[("Original headline / news link",origin.url)]+[(s.title,s.url) for s in candidates if s.url!=page.url][:6]+page.links
                return page
        # No pretending the exact story was fetched; offer concrete links.
        source.text="Publisher article could not be opened.\n\n"+source.text
        if urlsplit(origin.url).hostname!="news.google.com":
            source.links.append(("Try archived snapshot",":archive "+origin.url))
        source.links.extend(("Related coverage: "+s.title,s.url) for s in candidates[:8] if s.url!=origin.url)
        if origin.publisher_url and valid_link("",origin.publisher_url):
            source.links.append(("Publisher homepage (not article)",origin.publisher_url))
        return source

def normalize_doi(value):
    doi = unquote(value.strip())
    doi = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", doi, flags=re.I)
    return doi if re.fullmatch(r'10\.\d{4,9}/[^\s"<>]{1,260}',doi) else ""

async def doi_lookup(doi):
    """Parallel, explicitly open-access paper discovery; never bypass access controls."""
    doi=normalize_doi(doi)
    if not doi:return []
    canonical="https://doi.org/"+quote(doi,safe="/")
    async with web_session() as session:
        async def bounded(coro):
            try:return await asyncio.wait_for(coro,9)
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,KeyError,TypeError,AttributeError):return None
        async def epmc():
            records=await epmc_search(session,'DOI:"'+doi+'"',limit=4)
            for record in records:
                record.links=[(l,u) for l,u in record.links if not u.startswith(":doi ") and urlsplit(u).hostname!="doi.org"]
            return records
        async def get_json(url,params=None):
            raw,_=await fetch(session,url,params)
            return json.loads(raw)
        async def alex():
            params={"select":"id,doi,title,best_oa_location,open_access,locations"}
            if os.environ.get("OPENALEX_API_KEY"):params["api_key"]=os.environ["OPENALEX_API_KEY"]
            return await get_json("https://api.openalex.org/works/"+canonical,params)
        async def semantic():
            await paced("semantic-scholar",1.1)
            return await get_json("https://api.semanticscholar.org/graph/v1/paper/DOI:"+quote(doi,safe="/"),{"fields":"title,openAccessPdf,isOpenAccess,year"})
        async def unpaywall():
            email=os.environ.get("UNPAYWALL_EMAIL","").strip()
            if not email:return None
            return await get_json("https://api.unpaywall.org/v2/"+quote(doi,safe="/"),{"email":email})
        records,oa,ss,up,cr=await asyncio.gather(
            bounded(epmc()),bounded(alex()),bounded(semantic()),bounded(unpaywall()),
            bounded(get_json(CROSSREF+"/"+quote(doi,safe="/"))))
    records=records or [];oa=oa or {};ss=ss or {};up=up or {};cr=(cr or {}).get("message") or {}
    title=plain(oa.get("title") or ss.get("title") or up.get("title") or (cr.get("title") or [""])[0] or (records[0].title if records else doi),300)
    open_links=[];other_links=[];seen=set()
    def add(label,url,pdf=False,confirmed=True):
        if not url or url in seen or not valid_link(label,url) or urlsplit(url).hostname in ("doi.org","dx.doi.org"):return
        seen.add(url)
        (open_links if confirmed else other_links).append((label,":pdf "+url if pdf else url))
    # Europe PMC's explicit open content is preferred; other biomedical
    # full-text entries remain labeled publisher links.
    for record in records:
        for label,url in record.links:
            if "fullTextXML" in url:
                add("Read Europe PMC open full text",url)
    for loc in [oa.get("best_oa_location") or {},*(oa.get("locations") or [])[:20]]:
        if not isinstance(loc,dict) or not loc.get("is_oa"):continue
        add("Open PDF / OpenAlex",loc.get("pdf_url"),True)
        add("Open repository / OpenAlex",loc.get("landing_page_url"))
    if ss.get("isOpenAccess") or (ss.get("openAccessPdf") or {}).get("status") in ("GOLD","GREEN","HYBRID","BRONZE"):
        add("Open PDF / Semantic Scholar",(ss.get("openAccessPdf") or {}).get("url"),True)
    for loc in [up.get("best_oa_location") or {},*(up.get("oa_locations") or [])[:20]]:
        if not isinstance(loc,dict):continue
        add("Open PDF / Unpaywall",loc.get("url_for_pdf"),True)
        add("Open repository / Unpaywall",loc.get("url_for_landing_page") or loc.get("url"))
    for entry in cr.get("link",[])[:8]:
        if entry.get("content-type")=="application/pdf":
            add("Try publisher PDF (access may be restricted)",entry.get("URL"),True,False)
    if not (records or oa or ss or up or cr):return []
    abstract=plain(cr.get("abstract"),10000)
    if not abstract and records:
        abstract=records[0].text
    text="DOI: "+doi+"\n"+("Open-access locations found. Repository versions may differ from the publisher record." if open_links else "No open repository copy confirmed. Publisher access may be restricted.")
    if abstract:text+="\n\n"+abstract
    # One clear entry with readable copies first, then metadata and publisher.
    url=((cr.get("resource") or {}).get("primary") or {}).get("URL")
    add("Try publisher page (access may be restricted)",url,False,False)
    links=open_links[:12]+other_links[:5]
    return [Source(title,canonical,text,links,kind="paper")]+records[:3]
