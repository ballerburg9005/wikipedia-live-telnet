import sys
import unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"telnet-server"))
from knowledge import route_query
from singularity import overview,parse_csv,singularity_sources,row_source
from retrieval import relevance

class IndexTests(unittest.IsolatedAsyncioTestCase):
    def test_routes(self):
        for q in (":index",":singularity","https://singularity-index.org/","singularity-index.org",":feed https://singularity-index.org/"):
            self.assertEqual(route_query(q),("singularity",""))
        self.assertEqual(route_query(":index OpenRouter"),("singularity","OpenRouter"))
        self.assertNotEqual(route_query("https://singularity-index.org.evil.example/"),("singularity",""))
        self.assertTrue(relevance(overview(),"AGI"))
    async def test_native_search_and_caveats(self):
        rows=parse_csv(b"ID,Indicator,Definition,Limitations,Source\na,AI jobs,Employment,Cannot determine causation,https://example.org/data\nb,Semiconductors,Chip sales,Other causes,https://example.org/chips\n")
        with patch("singularity.load",new=AsyncMock(return_value=(rows,False))):
            items=await singularity_sources("AI jobs")
        self.assertEqual(len(items),1)
        self.assertIn("Cannot determine causation",items[0].text)
        self.assertIn(("Original data source","https://example.org/data"),items[0].links)
    def test_flat_and_invalid_source(self):
        row={"Indicator":"measure","Result":"Flat","2025":"1","2026":"2","Source link":"http://127.0.0.1/"}
        item=row_source("flat",row)
        self.assertIn("2026  2",item.text)
        self.assertNotIn(("Original data source","http://127.0.0.1/"),item.links)

if __name__=="__main__":unittest.main()
