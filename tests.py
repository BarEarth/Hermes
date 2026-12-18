import json, tempfile, unittest
from pathlib import Path
import server, intelligence, quant, operations, publicfeeds, datetime as dt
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
    def test_donchian(self):
        rows=[{'day':f'2026-11-{i+1:02}','open':10,'high':11,'low':9,'close':10,'volume':100} for i in range(10)]
        rows[3].update(close=12,high=13)
        rows[4].update(open=12,high=14,close=13)
        rows[5].update(open=13,high=14,close=14)
        r=quant.donchian({'TEST':rows},3,2,10)
        self.assertEqual(r['count'],1)
        self.assertEqual(r['trades'][0]['entry'],'2026-11-05')
        self.assertEqual(r['trades'][0]['exit'],'2026-11-06')
        self.assertAlmostEqual(r['mean'],(14*.999/(12*1.001)-1)*100)
        self.assertEqual(quant.donchian({'TEST':rows},3,2,10,end='2026-11-05')['count'],0)
    def test_indicators(self):
        rows=[{'day':(dt.date(2026,1,1)+dt.timedelta(days=i)).isoformat(),'close':100+i,'high':101+i,'low':99+i} for i in range(260)]
        v=quant.series_metrics(rows)
        self.assertAlmostEqual(v['r20'],(359/339-1)*100)
        self.assertAlmostEqual(v['ma20'],349.5)
        self.assertEqual(v['rsi14'],100)
        self.assertIsNotNone(v['vol20'])
        self.assertIsNotNone(v['atr14'])
        self.assertIsNone(quant.series_metrics(rows[:1])['r20'])
    def test_quality(self):
        rows=[{'ts':'2026-12-17','source':'A'},{'ts':'2026-12-16','source':'A'},{'ts':'2026-12-17','source':'B'},{'ts':'2026-12-17','source':'A'}]
        q=quant.session_quality(rows,5)
        self.assertEqual(q['latest_observed_date'],'2026-12-17')
        self.assertEqual(q['primary_source'],'A')
        self.assertEqual(q['primary_count'],2)
        self.assertEqual(q['old_date_count'],1)
    def test_provenance(self):
        p=Path(self.tmp.name)/'x.csv';p.write_text('symbol,date,open,high,low,close,volume\nNVDA,2026-12-15,99,105,98,100,1000\nNVDA,2026-12-16,100,112,99,110,2000\n')
        server.import_bars(p)
        x=server.dashboard()['quotes'][0]
        self.assertEqual(x['bar_sources'],{'CSV import':2})
        self.assertTrue(x['session_selected'])
        self.assertIsNotNone(x['collected'])
    def test_source_log(self):
        server.status('test','ok','test detail')
        self.assertEqual(server.dashboard()['source_history'][0]['source'],'test')
    def test_active_assets(self):
        rows=[{'symbol':'NVDA','name':'NVIDIA','exchange':'NASDAQ','status':'active','class':'us_equity','tradable':True},
              {'symbol':'BAD','status':'inactive','exchange':'NYSE','class':'us_equity'},
              {'symbol':'OTC','status':'active','exchange':'OTC','class':'us_equity'}]
        self.assertEqual([a['symbol'] for a in operations.active_assets(rows)],['NVDA'])
    def test_rotating(self):
        a,n=operations.rotating_batch(['A'],['A','B','C','D'],0,2)
        b,m=operations.rotating_batch(['A'],['A','B','C','D'],n,2)
        self.assertEqual(set(a+b),{'A','B','C','D'})
        self.assertEqual(m,1)
    def test_calendar(self):
        ics='BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nDTSTART;TZID=America/New_York:20261218T083000\nSUMMARY:Consumer Price Index\nEND:VEVENT\nEND:VCALENDAR'
        e=operations.parse_ics(ics)[0]
        self.assertEqual(e['timezone'],'America/New_York')
        self.assertEqual(e['start'],'2026-12-18T08:30:00')
    def test_fred_csv(self):
        text='observation_date,DGS10\n2026-11-01,4.2\n2026-11-02,.\n2026-11-03,4.3\n'
        self.assertEqual(len(operations.fred_csv(text,'DGS10')),2)
    def test_rotation(self):
        b={'A':[{'day':'2026-11-01','close':100},{'day':'2026-11-02','close':110}],
           'SPY':[{'day':'2026-11-01','close':100},{'day':'2026-11-02','close':102}]}
        x=operations.rotation({'T':'A B'},b,1)[0]
        self.assertEqual(x['coverage'],1);self.assertAlmostEqual(x['relative'],8)
    def test_impact(self):
        b={'A':[{'day':'2026-11-02','open':100,'close':102}]}
        n={'ts':'2026-11-01T12:00:00Z','symbols':['A'],'title':'Headline'}
        x=operations.headline_study([n,n],b)
        self.assertEqual(x['count'],1);self.assertAlmostEqual(x['mean'],2)
    def test_settings_security(self):
        orig=server.PRIVATE,server.PRIVATE_FILE,dict(server.CONFIG)
        try:
            server.PRIVATE=Path(self.tmp.name)/'private';server.PRIVATE_FILE=server.PRIVATE/'settings.json'
            with self.assertRaises(PermissionError):server.save_settings({'token':'incorrect'})
            v=server.save_settings({'token':server.SETTINGS_TOKEN,'alpaca_key':'dummy-local-test','extra_batch':240})
            self.assertTrue(v['credentials']['alpaca_key'])
            self.assertNotIn('dummy-local-test',json.dumps(v))
            self.assertTrue(server.PRIVATE_FILE.exists())
        finally:
            server.PRIVATE,server.PRIVATE_FILE=orig[:2]
            server.CONFIG.clear();server.CONFIG.update(orig[2])
    def test_bluesky(self):
        payload={'posts':[{'uri':'at://did:plc:abc/app.bsky.feed.post/123','record':{'text':'$NVDA test','createdAt':'2026-12-18T20:00:00Z'}}]}
        a=list(publicfeeds.bluesky(payload))[0]
        self.assertEqual(a['source'],'Bluesky');self.assertEqual(a['time_type'],'publication')
        self.assertTrue(a['url'].startswith('https://bsky.app/profile/'))
    def test_mastodon(self):
        a={'visibility':'public','content':'<p>AI &amp; semiconductor</p>','url':'https://mastodon.social/@test/1','created_at':'2026-12-18T20:00:00Z'}
        r=list(publicfeeds.mastodon([a,{**a,'visibility':'private'}]))
        self.assertEqual(len(r),1);self.assertEqual(r[0]['title'],'AI & semiconductor')
    def test_hn(self):
        a=list(publicfeeds.hackernews({'hits':[{'objectID':'123','title':'New optical chips','created_at':'2026-12-18T20:00:00Z'}]}))[0]
        self.assertEqual(a['url'],'https://news.ycombinator.com/item?id=123')
    def test_gdelt(self):
        a=list(publicfeeds.gdelt({'articles':[{'url':'https://example.com/story','title':'Earnings','seendate':'20261218T200000Z'}]}))[0]
        self.assertEqual(a['time_type'],'detected');self.assertEqual(a['ts'],'2026-12-18T20:00:00+00:00')
        server.insert_news('source','뉴스','Original publication','https://example.com/story','2026-12-18T19:00:00Z')
        server.insert_news(**a)
        self.assertEqual(server.dashboard()['news'][0]['source'],'source')
    def test_x_hidden_and_public_sources(self):
        server.insert_news('X','커뮤니티','Legacy X','https://x.com/i/web/status/1','2026-12-18T20:00:00Z')
        server.insert_news('Bluesky','커뮤니티','New source','https://bsky.app/profile/a/post/1','2026-12-18T20:00:00Z')
        self.assertEqual([r['source'] for r in server.dashboard()['news']],['Bluesky'])
        names=[a[0] for a in publicfeeds.tasks(server.CONFIG)]
        self.assertCountEqual(names,['Bluesky','Mastodon','Hacker News','GDELT'])
        self.assertNotIn('x_bearer',server.settings_view()['credentials'])
    def test_public_collect_fixture(self):
        from unittest.mock import patch
        before=dict(server.STATE);src=dict(server.CONFIG)
        try:
            server.STATE.pop('public_attempt',None)
            server.CONFIG['public_sources']={'bluesky':True,'mastodon':False,'hackernews':False,'gdelt':False}
            server.CONFIG['bluesky_queries']=['test']
            payload={'posts':[{'uri':'at://did:plc:abc/app.bsky.feed.post/1','record':{'text':'$NVDA test','createdAt':'2026-12-18T20:00:00Z'}}]}
            with patch.object(server,'request',return_value=payload) as mock:
                server.public_collect();server.public_collect()
                self.assertEqual(mock.call_count,1)
            self.assertEqual(server.dashboard()['news'][0]['source'],'Bluesky')
        finally:
            server.STATE.clear();server.STATE.update(before);server.CONFIG.clear();server.CONFIG.update(src)
if __name__=='__main__':unittest.main()
