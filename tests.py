import json, tempfile, unittest
from pathlib import Path
import server, intelligence, datetime as dt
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
        self.assertGreaterEqual(len(d['themes']),100)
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
    def test_import(self):
        path=Path(self.tmp.name)/'bars.csv'
        path.write_text('symbol,date,open,high,low,close,volume\nNVDA,2026-12-15,99,105,98,100,1000\nNVDA,2026-12-16,100,112,99,110,2000\n')
        self.assertEqual(server.import_bars(path),2)
        q=server.dashboard()['quotes'][0]
        self.assertAlmostEqual(q['change'],10); self.assertEqual(q['source'],'CSV import (EOD, date only)')
        path.write_text('symbol,date,open,high,low,close,volume\nNVDA,2026-12-17,100,90,99,110,2000\n')
        with self.assertRaises(ValueError):server.import_bars(path)
    def test_radar(self):
        t=dt.datetime(2026,12,18,tzinfo=dt.timezone.utc)
        a={'id':'1','ts':(t-dt.timedelta(hours=1)).isoformat(),'symbols':['NVDA'],'title':'AI chip earnings','source':'test'}
        b={**a,'id':'2','ts':(t-dt.timedelta(days=3)).isoformat()}
        r=intelligence.news_radar([a,a,b],t)
        self.assertEqual(r['ranks'][0]['mentions'],1);self.assertEqual(r['ranks'][0]['ratio'],7)
        self.assertIn('실적',a['topics'])
        self.assertEqual(intelligence.infer_symbols('$NVDA is near AI stocks',['NVDA','AI']),['NVDA'])
    def test_sec(self):
        d={'fields':['cik','name','ticker','exchange'],'data':[[320193,'APPLE INC','AAPL','Nasdaq']]}
        self.assertEqual(intelligence.parse_directory(d)[0]['cik'],'0000320193')
        annual={'start':'2025-01-01','end':'2025-12-31','filed':'2026-02-01','form':'10-K','val':1000}
        quarter={'start':'2026-01-01','end':'2026-03-31','filed':'2026-04-30','form':'10-Q','val':500}
        payload={'facts':{'us-gaap':{'Revenues':{'units':{'USD':[annual,quarter]}}}}}
        self.assertEqual(intelligence.latest_facts(payload)['Revenue']['val'],1000)
    def test_missing_date(self):
        server.insert_news('source','공식','No date','https://example.com/no-date',None)
        self.assertIsNone(server.dashboard()['news'][0]['ts'])
if __name__=='__main__':unittest.main()
