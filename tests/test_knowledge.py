import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"telnet-server"))
from knowledge import route_query,epmc_source,science_search,open_fulltext,open_source,title_match,parse_arxiv
from retrieval import Source,parse_feed
from console import History,read_command_line
import server
from terminal import Terminal, Keyboard
from test_gateway import Wire, keyboard

class KnowledgeTests(unittest.IsolatedAsyncioTestCase):
    def test_route_database_not_homepage(self):
        for query in ("artefin pubmed","pubmed artefin",":pubmed artefin","https://pubmed.ncbi.nlm.nih.gov/?term=artefin"):
            self.assertEqual(route_query(query),("pubmed","artefin"))
        self.assertEqual(route_query("https://pubmed.ncbi.nlm.nih.gov/30853893/"),("paper","30853893"))
        self.assertEqual(route_query("https://pmc.ncbi.nlm.nih.gov/articles/PMC6396024/"),("fulltext","PMC6396024"))
        self.assertEqual(route_query(":science quantum"),("science","quantum"))

    async def test_pubmed_real_abstraction_not_search_homepage(self):
        item={"title":"Artemin and an Artemin-Derived Peptide, Artefin","pmid":"30853893","pmcid":"PMC6396024","isOpenAccess":"Y","abstractText":"<p>Cell survival abstract.</p>","doi":"10.1000/test","authorString":"A B"}
        async def fetch(session,url,params):
            self.assertEqual(params["query"],"SRC:MED AND (artefin)")
            return json.dumps({"resultList":{"result":[item]}}),url
        with patch("knowledge.fetch",fetch), patch("knowledge.ncbi_search",side_effect=asyncio.TimeoutError):
            result=await science_search("pubmed","artefin")
        self.assertEqual(result[0].kind,"paper")
        self.assertIn("Cell survival abstract.",result[0].text)
        self.assertIn("PMC6396024/fullTextXML",result[0].links[0][1])

    async def test_open_access_text(self):
        async def fetch(session,url,params=None):
            self.assertEqual(params["metadataPrefix"],"pmc")
            return "<article><front><article-title>Paper title</article-title></front><body><sec><title>Methods</title><p>Methods text.</p></sec><sec><title>Results</title><p>Results text.</p></sec></body></article>",url
        with patch("knowledge.fetch",fetch):
            results=await open_fulltext("PMC6396024")
        self.assertIn("== Results ==",results[0].text)
        self.assertIn("Methods text.",results[0].text)
        self.assertEqual(await open_fulltext("http://localhost"),[])

    def test_atom_and_publisher_feed_content(self):
        xml='<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>A science story</title><link>https://example.org/story</link><source url="https://example.org">Publisher</source><description>Summary</description><content:encoded><![CDATA[<p>Actual feed body.</p>]]></content:encoded></item></channel></rss>'
        result=parse_feed(xml)
        self.assertEqual(result[0].publisher_url,"https://example.org")
        self.assertEqual(result[0].feed_body,"Actual feed body.")
        atom='<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Physics research</title><link href="https://arxiv.org/abs/1234.12345"/><id>https://arxiv.org/abs/1234.12345</id><summary>Test abstract.</summary><published>2026-12-19T00:00:00Z</published><author><name>Test Person</name></author></entry></feed>'
        self.assertEqual(parse_feed(atom)[0].url,"https://arxiv.org/abs/1234.12345")
        self.assertIn("preprint",parse_arxiv(atom)[0].text)
        self.assertEqual(parse_feed('<!DOCTYPE foo [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss/>'),[])
        self.assertEqual(parse_feed('<rss><channel><item><title>Bad link</title><link>http://127.0.0.1/</link></item></channel></rss>'),[])

    def test_partial_feed_keeps_completed_entries(self):
        xml='<rss><channel><item><title>First</title><link>https://example.org/first</link></item><item><title>Cut'
        self.assertEqual([s.title for s in parse_feed(xml)],["First"])

    def test_title_matching(self):
        self.assertTrue(title_match("Nvidia CEO Jensen Huang Says AGI Has Arrived With OpenAI's GPT-6 Astra - Publisher","Age of AGI has arrived with OpenAI’s GPT-6 Astra, says Nvidia CEO Jensen Huang"))
        self.assertFalse(title_match("Nvidia CEO Jensen Huang Says AGI Has Arrived With OpenAI's GPT-6 Astra - Publisher","NVIDIA shares rise"))
        self.assertFalse(title_match("News","Weather"))

    async def test_lazy_alternate_coverage_explicit(self):
        source=Source("Nvidia CEO Jensen Huang Says AGI Has Arrived With OpenAI GPT-6 Astra - Publisher","https://news.google.com/rss/articles/ABC","Original preview",snippet_only=True,publisher_url="https://publisher.example/",kind="feed")
        alturl="https://example.org/jensen-agi"
        async def fetch(session,url,params=None):
            if "publisher.example" in url:
                return "<rss><channel/></rss>",url
            if url=="https://www.bing.com/news/search":
                return '<rss><channel><item><title>Age of AGI has arrived with OpenAI GPT-6 Astra says Nvidia CEO Jensen Huang</title><link>'+alturl+'</link></item></channel></rss>',url
            if url==alturl:
                return "<title>Age of AGI has arrived with OpenAI GPT-6 Astra says Nvidia CEO Jensen Huang</title><article><p>"+("Article content about research and AI developments. "*10)+"</p></article>",url
            if url==source.url or url.startswith(("https://html.duckduckgo.com/","https://lite.duckduckgo.com/","https://www.bing.com/search")):raise ValueError("unavailable")
            raise AssertionError(url)
        with patch("knowledge.fetch",fetch):
            out=await open_source(source)
        self.assertEqual(out.url,alturl)
        self.assertIn("not the original article",out.text)
        self.assertIn("Article content",out.text)
        self.assertTrue(out.opened)

    async def test_publisher_feed_body_when_article_unavailable(self):
        source=Source("Real article","https://example.org/article","Summary",snippet_only=True,kind="feed",feed_body="Publisher body. "*30)
        async def fail(*args,**kwargs):
            raise ValueError("blocked")
        with patch("knowledge.fetch",fail):
            out=await open_source(source)
        self.assertIn("Publisher-provided feed text",out.text)
        self.assertTrue(out.opened)
        self.assertFalse(out.snippet_only)

class ConsoleTests(unittest.IsolatedAsyncioTestCase):
    async def test_history_arrow_and_edit(self):
        history=History();history.add(":web artefin pubmed");history.add(":science quantum")
        for profile in ("ansi","vt52"):
            wire=Wire(); term=Terminal(wire,profile=profile,cols=40)
            result=await read_command_line(term,keyboard(b"\x1b[A\x1b[A\x1b[B\x1b[D\x7fX\r\n"),"Wiki> ",history,server.read_line_custom)
            self.assertEqual(result,":science quantXm")
        # The tested sequence edits the character preceding final m.
    async def test_tab_completion_and_history_prefix(self):
        history=History();history.add(":web artefin pubmed")
        term=Terminal(Wire(),profile="ansi")
        self.assertEqual(await read_command_line(term,keyboard(b":pub\tartefin\r\n"),"Wiki> ",history,server.read_line_custom),":pubmed artefin")
        self.assertEqual(await read_command_line(term,keyboard(b":web ar\t\r\n"),"Wiki> ",history,server.read_line_custom),":web artefin pubmed")
    async def test_dumb_mode_no_escape_output(self):
        w=Wire();term=Terminal(w,profile="osborne",cols=52)
        self.assertEqual(await read_command_line(term,keyboard(b"normal\r\n"),"Wiki> ",History(),server.read_line_custom),"normal")
        self.assertNotIn(b"\x1b",w.data)
    async def test_return_to_same_menu_position(self):
        w=Wire();term=Terminal(w,profile="ansi",cols=80)
        result=await server.select_option(["One","Two","Three"],term,keyboard(b"\r\n"),term.body_rows,"",initial_index=2)
        self.assertEqual(result,2)
        self.assertIn(b"2. -> Three",w.data)

class NativePubmedTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_esearch_and_efetch(self):
        async def fetch(session,url,params):
            if url.endswith("esearch.fcgi"):
                self.assertEqual(params["term"],"artefin")
                return '{"esearchresult":{"idlist":["30853893"]}}',url
            self.assertEqual(params["id"],"30853893")
            return """<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>30853893</PMID><Article><ArticleTitle>Artefin study</ArticleTitle><Journal><Title>Journal</Title><JournalIssue><PubDate><Year>2019</Year></PubDate></JournalIssue></Journal><Abstract><AbstractText Label="METHODS">Study abstract</AbstractText></Abstract></Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="pmc">PMC6396024</ArticleId><ArticleId IdType="doi">10.1234/test</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>""",url
        async def no_wait(*args): pass
        with patch("knowledge.fetch",fetch),patch("knowledge.paced",no_wait):
            result=await science_search("pubmed","artefin")
        self.assertIn("Indexed by PubMed",result[0].text)
        self.assertIn("METHODS: Study abstract",result[0].text)
        self.assertIn("PMC6396024/fullTextXML",result[0].links[0][1])

    def test_article_body_div_selected_over_header(self):
        from retrieval import extract_text
        title,text=extract_text("<title>News title</title><main><h1>Headline</h1><p>Share Icon Copy Link Share on social platforms</p></main><div class='article-body'>"+("Real publisher article text about a scientific discovery. "*20)+"</div>","",18000)
        self.assertIn("Real publisher article text",text)
        self.assertNotIn("Share Icon",text)
