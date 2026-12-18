import json, tempfile, unittest
from pathlib import Path
import server
class TestHermes(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.original=server.DB
        server.DB=Path(self.tmp.name)/'test.sqlite'
        server.init()
    def tearDown(self):
        server.DB=self.original;self.tmp.cleanup()
    def test_empty(self):
        d=server.dashboard()
        self.assertEqual(d['quotes'],[])
        self.assertEqual(len(d['themes']),40)
        self.assertGreater(d['coverage'],200)
    def test_metrics(self):
        with server.connect() as c:
            c.execute('INSERT INTO quotes VALUES(?,?,?,?,?,?,?,?,?)',('NVDA',110,100,102,112,99,200,'2026-12-17T21:00:00Z','test'))
            for i in range(1,22):c.execute('INSERT INTO bars VALUES(?,?,?,?,?,?,?)',('NVDA',f'2026-11-{i:02}',90,100,80,90,100))
        r=server.dashboard()['quotes'][0]
        self.assertAlmostEqual(r['change'],10)
        self.assertEqual(r['dollar_volume'],22000)
        self.assertEqual(r['rvol'],2)
        self.assertTrue(r['breakout'])
    def test_news(self):
        server.insert_news('source','뉴스','Test $NVDA','https://example.com/1','2026-12-17T21:00:00Z')
        server.insert_news('source','뉴스','Test $NVDA','https://example.com/1','2026-12-17T21:00:00Z')
        server.insert_news('source','뉴스','bad','javascript:alert(1)',None)
        d=server.dashboard()['news']
        self.assertEqual(len(d),1);self.assertEqual(d[0]['symbols'],['NVDA'])
if __name__=='__main__':unittest.main()
