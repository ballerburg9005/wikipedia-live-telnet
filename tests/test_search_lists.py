"""Sparse provider coverage, genuine publisher links, readable vintage rows."""
import unittest
from unittest.mock import AsyncMock,patch
from retrieval import Source,retrieve,short_publication_date,section_url,section_candidates
from knowledge import open_source
from server import source_list_suffix,result_row,select_sources
from terminal import Terminal
from test_gateway import Wire,keyboard

class SearchLists(unittest.IsolatedAsyncioTestCase):
    def test_dates_and_columns(self):
        for date,expected in (("2026-2-3","02/26"),("2026-02","02/26"),("2026","2026"),("Mon, 21 Dec 2026 11:25:00 GMT","12/26"),("February 3, 2026","02/26"),("2026 Feb 12","02/26"),("2026 February","02/26"),("2026 2 12","02/26"),("2024 Dec-Jan","2024"),("2024 Winter","2024"),("",""),("unknown","")):
            self.assertEqual(short_publication_date(date),expected)
        for cols in (40,80,132):
            for enc in ("ascii","utf-8"):
                term=Terminal(Wire(),cols=cols,encoding=enc)
                source=Source("長い Neurogenic molecule "+ "long title "*20,"https://example.org/article","",kind="paper",published="2026-02-01")
                for i in (0,10,101):
                    suffix=source_list_suffix(source)
                    line=result_row(term,i,True,source.title,suffix)
                    self.assertTrue(line.endswith("02/26/p"))
                    self.assertEqual(term.cell_width(line),term.width)
    async def test_vintage_selection_dates_and_arrows(self):
        wire=Wire();term=Terminal(wire,cols=80,profile="osborne")
        items=[Source("First very long paper title "*6,"https://example.org/1","",kind="paper",published="2026-02"),Source("Second","https://example.org/2","",published="2020-03")]
        self.assertEqual(await select_sources(items,term,keyboard(b"j\r"),10,"Results"),1)
        self.assertIn(b"02/26/p",wire.data);self.assertIn(b"03/20",wire.data)
        self.assertNotIn(b"[paper]",wire.data)
    async def test_search_uses_fallback_when_results_sparse_and_expands_section(self):
        section="https://publisher.example/category/ai"
        articles=[f"https://publisher.example/technology/story-{i}" for i in range(14)]
        titles=[f"Artificial general intelligence research report number {i}" for i in range(14)]
        site='<title>AI news</title><main>'+''.join(f'<article><a href="{u}">{t}</a><time datetime="2026-02-03">February 3</time></article>' for u,t in zip(articles,titles))+'</main>'
        def rss():
            return "<rss><channel>"+''.join(f"<item><title>{t}</title><link>{u}</link><description>AGI research and evidence</description><pubDate>Tue, 03 Feb 2026 12:00:00 GMT</pubDate></item>" for u,t in zip(articles,titles))+"</channel></rss>"
        async def fake_fetch(session,url,params=None):
            if "duckduckgo" in url:return "",url
            if "wiby.me" in url:return "[]",url
            if "hn.algolia.com" in url:return '{"hits":[]}',url
            if "bing.com/search" in url:
                return ('<rss><channel/></rss>' if params.get("format")=="rss" else '<li class="b_algo"><h2><a href="'+section+'">AI artificial general intelligence news</a></h2><p>AGI headline preview</p></li>'),url
            if "news.google.com/rss/search" in url:return rss(),url
            if url==section:return site,url
            if url in articles:return '<title>'+titles[articles.index(url)]+'</title><article><p>'+("Actual artificial general intelligence research evidence and methodology. "*8)+'</p></article>',url
            raise AssertionError(url)
        with patch("retrieval.fetch",fake_fetch),patch("source_index.curated",new=AsyncMock(return_value=[])),patch("retrieval.wiki_evidence",new=AsyncMock(return_value=[])):
            result=await retrieve("AGI")
        self.assertGreaterEqual(len(result),12)
        self.assertNotIn(section,[r.url for r in result])
        self.assertTrue(all(r.published for r in result))
        self.assertTrue(any(not r.snippet_only for r in result))
    async def test_category_is_not_article_and_links_are_real(self):
        section="https://publisher.example/category/ai"
        article="https://publisher.example/technology/agi-research"
        site=f'<title>Artificial intelligence news</title><article><a href="{article}">Artificial general intelligence research published today</a></article>'
        self.assertTrue(section_url(section));self.assertFalse(section_url(article))
        self.assertEqual(section_candidates(site,section,"AGI")[0].url,article)
        source=Source("Artificial intelligence News & Updates",section,"Headline search snippet",published="2026-02-03",snippet_only=True,kind="feed")
        with patch("knowledge.fetch",new=AsyncMock(return_value=(site,section))):
            opened=await open_source(source)
        self.assertIn("publisher index",opened.text)
        self.assertIn(article,[u for _,u in opened.links])
        self.assertFalse(opened.published)
        with patch("retrieval.fetch",new=AsyncMock(return_value=(site,section))):
            direct=await retrieve(section)
        self.assertEqual(len(direct),1)
        self.assertEqual(direct[0].url,article)
        self.assertTrue(direct[0].snippet_only)

    async def test_no_exact_news_relaxes_only_coverage_qualifier(self):
        from datetime import datetime, timezone, timedelta
        from email.utils import format_datetime
        from retrieval import broader_news_query, retrieve_evidence
        fresh=format_datetime(datetime.now(timezone.utc)-timedelta(days=1))
        old=format_datetime(datetime.now(timezone.utc)-timedelta(days=90))
        def item(label,slug,date):
            return f"<item><title>{label}</title><link>https://news.google.com/rss/articles/{slug}</link><pubDate>{date}</pubDate></item>"
        body="<rss><channel>"+item("OpenAI announces AGI milestone","new",fresh)+item("AGI stock price today","finance",fresh)+item("AGI Jambor concert","unrelated",fresh)+item("OpenAI discusses AGI","old",old)+item("OpenAI debates AGI","undated","")+"</channel></rss>"
        async def fake_fetch(session,url,params=None):
            if "news.google.com" in url:return body,url
            if "bing.com" in url:return "<rss><channel/></rss>",url
            if "hn.algolia.com" in url:return '{"hits":[]}',url
            raise AssertionError(url)
        self.assertEqual(broader_news_query("AGI research latest"),"AGI")
        self.assertEqual(broader_news_query("AGI Nvidia latest"),"")
        self.assertEqual(broader_news_query("research latest"),"")
        with patch("retrieval.fetch",fake_fetch),patch("source_index.curated",new=AsyncMock(return_value=[])):
            result=await retrieve("AGI research latest")
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].related_query,"AGI")
        self.assertIn("Broader topic result: AGI",result[0].text)
        with patch("retrieval.retrieve",new=AsyncMock(return_value=result)),patch("knowledge.open_source",new=AsyncMock(return_value=Source("OpenAI announces AGI milestone","https://publisher.example/agi","Confirmed text",published=fresh))):
            evidence=await retrieve_evidence("AGI research latest")
        self.assertEqual(len(evidence),1)
        self.assertIn("Broader topic result: AGI",evidence[0].text)
