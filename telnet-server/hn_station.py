"""Read-only native Hacker News lists and comment threads."""
import asyncio
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
import aiohttp
from bs4 import BeautifulSoup
from retrieval import Source, fetch, feed_content, validate_url, web_session

ROOT="https://news.ycombinator.com"
LISTS={"":"news","top":"news","new":"newest","newest":"newest","best":"best","ask":"ask","show":"show","jobs":"jobs"}
LIST_PATHS=set(LISTS.values())
MAX_COMMENTS=45
MAX_THREAD_CHARS=16000

def hn_url(url):
    """Recognize only public read-only HN list/item URLs, never login/actions."""
    try:
        validate_url(url)
        p=urlsplit(url)
        if p.hostname!="news.ycombinator.com":return ""
        q=parse_qs(p.query)
        path=p.path.strip("/")
        if path=="item":
            ident=q.get("id",[""])[0]
            return ROOT+"/item?id="+ident if re.fullmatch(r"[0-9]{1,12}",ident) else ""
        if path not in LIST_PATHS and path!="":return ""
        # HN's own pagination uses p, next, n. Keep only bounded numbers.
        params={k:v[0] for k,v in q.items() if k in ("p","next","n") and re.fullmatch(r"[0-9]{1,12}",v[0])}
        return ROOT+"/"+(path or "news")+("?" + urlencode(params) if params else "")
    except (ValueError,TypeError):
        return ""

def thread_url(url):
    canonical=hn_url(url)
    return canonical if canonical.startswith(ROOT+"/item?id=") else ""

def discussion_link(source):
    if thread_url(source.url):return ""
    for label,url in source.links:
        link=thread_url(url)
        if link and (label=="Hacker News discussion" or
                     label.casefold()=="comments" and source.publisher=="news.ycombinator.com"):
            return link
    return ""

def _text(node):
    return " ".join(node.get_text(" ",strip=True).split()) if node else ""

def _date(node):
    raw=node.get("title","") if node else ""
    try:
        stamp=datetime.fromisoformat(raw.split()[0].replace("Z","+00:00"))
        return stamp.replace(tzinfo=timezone.utc).isoformat() if stamp.tzinfo is None else stamp.isoformat()
    except (ValueError,IndexError,TypeError):
        return ""

def _metadata(row,ident):
    sub=row.find_next_sibling("tr")
    sub=sub.select_one(".subtext") if sub else None
    if not sub:return "", ""
    parts=[]
    if score:=_text(sub.select_one(".score")):parts.append(score)
    if user:=_text(sub.select_one('a[href^="user?id="]')):parts.append("by "+user)
    for a in sub.select("a[href]"):
        if thread_url(urljoin(ROOT+"/",a["href"]))==ROOT+"/item?id="+ident and re.search(r"\b(comments?|discuss)\b",_text(a),re.I):
            parts.append(_text(a));break
    return " | ".join(parts),_date(sub.select_one(".age"))

def _article(row):
    anchor=row.select_one(".titleline > a[href]")
    if not anchor:return "", ""
    title=_text(anchor)[:300]
    url=urljoin(ROOT+"/",anchor["href"])
    try:validate_url(url)
    except (ValueError,TypeError):return "", ""
    return title,url

def parse_hn_list(raw,base):
    soup=BeautifulSoup(raw,"html.parser")
    result=[]
    for row in soup.select("tr.athing.submission, tr.athing:not(.comtr)")[:30]:
        ident=str(row.get("id",""))
        title,url=_article(row)
        if not title or not re.fullmatch(r"[0-9]{1,12}",ident):continue
        thread=ROOT+"/item?id="+ident
        meta,date=_metadata(row,ident)
        links=[("Hacker News discussion",thread)]
        if url!=thread:links.insert(0,("Open linked article",url))
        result.append(Source(title,url,meta or "Hacker News submission.",links,published=date,
                             publisher=urlsplit(url).hostname or "Hacker News",kind="feed",snippet_only=True,priority=2))
    if result:
        more=soup.select_one("a.morelink[href]")
        next_url=hn_url(urljoin(base,more["href"])) if more else ""
        if next_url and next_url!=base:
            result.append(Source("More Hacker News stories",next_url,"Enter opens the next list of stories.",
                                 [("Next page",next_url)],publisher="Hacker News",opened=True))
    return result

def parse_hn_thread(raw,url):
    soup=BeautifulSoup(raw,"html.parser")
    story=soup.select_one("tr.athing.submission") or soup.select_one("tr.athing:not(.comtr)")
    title,article=_article(story) if story else ("","")
    ident=str(story.get("id","")) if story else ""
    meta,date=_metadata(story,ident) if story else ("","")
    rows=soup.select("tr.comtr")
    if not story and not rows:return None
    title=title or _text(soup.title).removesuffix(" | Hacker News") or "Hacker News comment thread"
    links=[]
    if article and thread_url(article)!=url:links.append(("Open linked article",article))
    lines=["Hacker News / public discussion"]
    if meta:lines.append(meta)
    top=soup.select_one(".toptext")
    if top:
        body,embedded=feed_content(str(top),url)
        if body:lines+=["","Submission:",body[:3500]]
        for label,target in embedded:
            if target not in {u for _,u in links}:links.append((label,target))
    count=0
    used=sum(map(len,lines))
    for row in rows:
        ident=str(row.get("id",""))
        content=row.select_one(".commtext")
        if not content or not re.fullmatch(r"[0-9]{1,12}",ident):continue
        _,embedded=feed_content(str(content),url)
        # HN comments can have free text before the first <p>; keep it.
        body=_text(content)
        if not body:continue
        user=_text(row.select_one('.comhead a[href^="user?id="]')) or "[unknown]"
        stamp=_date(row.select_one(".comhead .age"))
        ind=row.select_one("td.ind")
        level=ind.get("indent","0") if ind else "0"
        level=min(7,int(level)) if str(level).isdigit() else 0
        heading="  "*level+("> " if level else "")+user+(" / "+stamp[:16].replace("T"," ")+" UTC" if stamp else "")
        block=heading+"\n"+body[:2200]+(" [comment truncated]" if len(body)>2200 else "")
        if count>=MAX_COMMENTS or used+len(block)>MAX_THREAD_CHARS:break
        lines+=["",block];used+=len(block);count+=1
        permalink=ROOT+"/item?id="+ident
        if permalink!=url and len(links)<28:links.append(("Comment by "+user,permalink))
        for label,target in embedded[:2]:
            if len(links)<28 and target not in {u for _,u in links}:links.append((label,target))
    lines+=["",f"Showing {count} comments from the retrieved page. Enter opens article, comment subthreads or linked sources."]
    if len(rows)>count:lines.append("Some comments were omitted; this terminal view is bounded.")
    return Source(title[:300],url,"\n".join(lines),links,published=date,publisher="Hacker News",opened=True)

async def read_hn(term):
    term=term.strip()
    force_search=term.lower().startswith("search ")
    if force_search:term=term[7:].strip()
    url="" if force_search else hn_url(term)
    if not force_search and not url and term.lower() in LISTS:url=ROOT+"/"+LISTS[term.lower()]
    if not force_search and not url and re.fullmatch(r"item [0-9]{1,12}",term,re.I):
        url=ROOT+"/item?id="+term.split()[1]
    try:
        async with web_session() as session:
            if url:
                raw,_=await fetch(session,url)
                if thread_url(url):
                    thread=await asyncio.to_thread(parse_hn_thread,raw,url)
                    return [thread] if thread else []
                results=await asyncio.to_thread(parse_hn_list,raw,url)
                if results:return results
                if url==ROOT+"/news":
                    from retrieval import parse_feed
                    raw,final=await fetch(session,ROOT+"/rss")
                    return parse_feed(raw,base=final,limit=30)
                return []
            from source_index import parse_hn
            raw,_=await fetch(session,"https://hn.algolia.com/api/v1/search",{"query":term[:200],"tags":"story","hitsPerPage":"30"})
            return parse_hn(raw)
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError):
        if url==ROOT+"/news":
            from retrieval import parse_feed
            try:
                async with web_session() as session:
                    raw,final=await fetch(session,ROOT+"/rss")
                    return await asyncio.to_thread(parse_feed,raw,final,30)
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError):pass
        return []
