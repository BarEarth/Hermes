"""Hermes local research terminal. Python 3.10+, stdlib only."""
import intelligence
import csv, datetime as dt, hashlib, json, os, re, sqlite3, threading, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'; DATA.mkdir(exist_ok=True)
CONFIG=json.loads((ROOT/'config.example.json').read_text(encoding='utf-8'))
if (ROOT/'config.json').exists(): CONFIG.update(json.loads((ROOT/'config.json').read_text(encoding='utf-8')))
for k in ('alpaca_key','alpaca_secret','x_bearer','reddit_token','instagram_token'):
    CONFIG[k]=os.getenv('HERMES_'+k.upper(),CONFIG[k])
THEMES=json.loads((ROOT/'universe.json').read_text(encoding='utf-8'))
ETF='SPY QQQ DIA IWM VTI XLK XLF XLE XLU XLI XLY XLP XLV XLB XLC XLRE SMH SOXX XBI ARKK TLT GLD SLV USO HYG'.split()
SYMBOLS=sorted(set(' '.join(THEMES.values()).split()+ETF+CONFIG['additional_symbols']))
DB=DATA/'hermes.sqlite'; SEC_LOCK=threading.Lock(); LOCK=threading.Lock(); STATE={'running':False,'checked':None,'sources':{}}
UTC=dt.timezone.utc
def now(): return dt.datetime.now(UTC).isoformat()
def connect():
    c=sqlite3.connect(DB,timeout=20);c.row_factory=sqlite3.Row;return c
def init():
    with connect() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS quotes(symbol TEXT PRIMARY KEY, price REAL, prev REAL, open REAL, high REAL, low REAL, volume REAL, ts TEXT, source TEXT);
        CREATE TABLE IF NOT EXISTS bars(symbol TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(symbol,day));
        CREATE TABLE IF NOT EXISTS news(id TEXT PRIMARY KEY, source TEXT, category TEXT, title TEXT, url TEXT, ts TEXT, symbols TEXT);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, symbol TEXT, ts TEXT, kind TEXT, change REAL, price REAL);
        CREATE TABLE IF NOT EXISTS snapshots(ts TEXT PRIMARY KEY, payload TEXT);
        CREATE TABLE IF NOT EXISTS directory(symbol TEXT PRIMARY KEY,cik TEXT,name TEXT,exchange TEXT);
        CREATE TABLE IF NOT EXISTS company_cache(symbol TEXT PRIMARY KEY,ts TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS macro(id TEXT PRIMARY KEY,ts TEXT,payload TEXT);""")
def request(url,params=None,headers=None,raw=False):
    if params: url+=('?' if '?' in url else '&')+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={'User-Agent':CONFIG['user_agent'],**(headers or {})})
    with urllib.request.urlopen(req,timeout=12) as r:
        b=r.read(15_000_000)
    return b if raw else json.loads(b)
def status(name,state,detail=''):
    with LOCK: STATE['sources'][name]={'state':state,'detail':detail,'checked':now()}
def safe_url(u): return u if urllib.parse.urlparse(u).scheme in ('http','https') else ''
def insert_news(source,category,title,url,ts,symbols=None):
    url=safe_url(url or ''); title=' '.join((title or '').split())[:500]
    if not url or not title: return
    if not symbols:
        with connect() as c: dirs=c.execute('SELECT symbol,name FROM directory WHERE symbol IN ('+','.join('?' for _ in SYMBOLS)+')',SYMBOLS).fetchall() if len(SYMBOLS)<900 else []
        symbols=intelligence.infer_symbols(title,SYMBOLS,{r['symbol']:r['name'] for r in dirs})
    stamp=intelligence.parse_time(ts); ts=stamp.isoformat() if stamp else None
    nid=hashlib.sha256(url.encode()).hexdigest()[:24]
    with connect() as c: c.execute('INSERT OR REPLACE INTO news VALUES(?,?,?,?,?,?,?)',(nid,source,category,title,url,ts,json.dumps(symbols)))
def feed(item):
    name=item['name']
    try:
        root=ET.fromstring(request(item['url'],raw=True))
        for e in root.findall('.//item')+root.findall('.//{*}entry'):
            t=e.findtext('title') or e.findtext('{*}title'); link=e.findtext('link') or ''
            if not link:
                el=e.find('{*}link');link=el.get('href','') if el is not None else ''
            stamp=e.findtext('pubDate') or e.findtext('{*}published') or e.findtext('{*}updated')
            if stamp:
                try:
                    from email.utils import parsedate_to_datetime
                    stamp=parsedate_to_datetime(stamp).isoformat()
                except (ValueError,TypeError):
                    try: stamp=dt.datetime.fromisoformat(stamp.replace('Z','+00:00')).isoformat()
                    except ValueError: stamp=None
            insert_news(name,item.get('category','뉴스'),t,link,stamp)
        status(name,'ok')
    except Exception as e: status(name,'error',type(e).__name__)
def alpaca(hist=False):
    h={'APCA-API-KEY-ID':CONFIG['alpaca_key'],'APCA-API-SECRET-KEY':CONFIG['alpaca_secret']}
    if not all(h.values()):
        status('Alpaca 시세','key_required','config.json 또는 환경변수 설정');status('Alpaca News','key_required');return
    feedname=CONFIG['alpaca_feed']
    try:
        total=0
        for offset in range(0,len(SYMBOLS),100):
            syms=SYMBOLS[offset:offset+100]
            result=request('https://data.alpaca.markets/v2/stocks/snapshots',{'symbols':','.join(syms),'feed':feedname},h)
            with connect() as c:
                for s,v in result.items():
                    day=v.get('dailyBar') or {};prev=v.get('prevDailyBar') or {};trade=v.get('latestTrade') or {}
                    price=day.get('c');pc=prev.get('c');stamp=day.get('t')
                    if not price or not pc or not stamp: continue
                    c.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?,?,?,?,?)',(s,price,pc,day.get('o'),day.get('h'),day.get('l'),day.get('v'),stamp,'Alpaca '+feedname))
                    ch=(price/pc-1)*100
                    if ch>=10 or ch<=-10:
                        kind='급등 10%+' if ch>=10 else '급락 -10%'
                        eid=stamp[:10]+s+kind
                        c.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?)',(eid,s,now(),kind,ch,price))
                    total+=1
            if hist:
                p={'symbols':','.join(syms),'timeframe':'1Day','start':(dt.date.today()-dt.timedelta(days=CONFIG['history_days'])).isoformat(),'feed':feedname,'limit':10000,'adjustment':'split'}
                for _ in range(20):
                    r=request('https://data.alpaca.markets/v2/stocks/bars',p,h)
                    with connect() as c:
                        for s,rows in r.get('bars',{}).items():
                            c.executemany('INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?)',[(s,b['t'][:10],b['o'],b['h'],b['l'],b['c'],b['v']) for b in rows])
                    if not r.get('next_page_token'): break
                    p['page_token']=r['next_page_token']
        status('Alpaca 시세','ok',f'{total}/{len(SYMBOLS)} · {feedname}')
        with connect() as c:
            rows=[dict(r) for r in c.execute('SELECT * FROM quotes')]
            c.execute('INSERT OR REPLACE INTO snapshots VALUES(?,?)',(now(),json.dumps(rows)))
    except Exception as e: status('Alpaca 시세','error',type(e).__name__)
    try:
        r=request('https://data.alpaca.markets/v1beta1/news',{'limit':50,'sort':'desc'},h)
        for n in r.get('news',[]): insert_news(n.get('source','Alpaca'),'뉴스',n.get('headline'),n.get('url'),n.get('created_at'),n.get('symbols'))
        status('Alpaca News','ok')
    except Exception as e: status('Alpaca News','error',type(e).__name__)
def social():
    k=CONFIG['x_bearer']
    if k:
        try:
            r=request('https://api.x.com/2/tweets/search/recent',{'query':CONFIG['x_query'],'max_results':50,'tweet.fields':'created_at'}, {'Authorization':'Bearer '+k})
            for p in r.get('data',[]): insert_news('X','커뮤니티',p['text'],'https://x.com/i/web/status/'+p['id'],p.get('created_at'))
            status('X','ok')
        except Exception as e: status('X','error',type(e).__name__)
    else: status('X','key_required')
    k=CONFIG['reddit_token']
    if k:
        try:
            for sub in CONFIG['reddit_subreddits']:
                r=request('https://oauth.reddit.com/r/'+urllib.parse.quote(sub)+'/new',{'limit':25},{'Authorization':'Bearer '+k})
                for p in r.get('data',{}).get('children',[]):
                    v=p['data'];insert_news('Reddit / '+sub,'커뮤니티',v['title'],'https://reddit.com'+v['permalink'],dt.datetime.fromtimestamp(v['created_utc'],UTC).isoformat())
            status('Reddit','ok')
        except Exception as e: status('Reddit','error',type(e).__name__)
    else: status('Reddit','key_required')
    if CONFIG['instagram_token'] and CONFIG['instagram_user_id'] and CONFIG['instagram_hashtag_ids']:
        try:
            for tag in CONFIG['instagram_hashtag_ids']:
                r=request('https://graph.facebook.com/v25.0/'+str(tag)+'/recent_media',{'user_id':CONFIG['instagram_user_id'],'fields':'id,caption,permalink,timestamp','access_token':CONFIG['instagram_token']})
                for p in r.get('data',[]): insert_news('Instagram','커뮤니티',p.get('caption'),p.get('permalink'),p.get('timestamp'))
            status('Instagram','ok','승인된 해시태그만')
        except Exception as e: status('Instagram','error',type(e).__name__)
    else: status('Instagram','key_required','승인된 Meta 앱 및 태그 ID 필요')
    status('Bloomberg','license_required','계약된 피드 등록 필요')
def refresh_directory():
    try:
        with connect() as c: count=c.execute('SELECT COUNT(*) FROM directory').fetchone()[0]
        if count and STATE.get('directory_day')==dt.date.today().isoformat():return
        r=request('https://www.sec.gov/files/company_tickers_exchange.json')
        rows=intelligence.parse_directory(r)
        if not rows:raise ValueError('empty directory')
        with connect() as c:
            c.execute('DELETE FROM directory')
            c.executemany('INSERT INTO directory VALUES(?,?,?,?)',[(v['symbol'],v['cik'],v['name'],v['exchange']) for v in rows])
        STATE['directory_day']=dt.date.today().isoformat()
        status('SEC 기업 목록','ok',str(len(rows))+' ticker associations (가격 수집과 별개)')
    except Exception as e:status('SEC 기업 목록','error',type(e).__name__)
def company_lookup(symbol):
    if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,11}',symbol):return {'error':'invalid symbol'}
    with SEC_LOCK:
        with connect() as c:
            cached=c.execute('SELECT * FROM company_cache WHERE symbol=?',(symbol,)).fetchone()
            row=c.execute('SELECT * FROM directory WHERE symbol=?',(symbol,)).fetchone()
        if cached and (dt.datetime.now(UTC)-dt.datetime.fromisoformat(cached['ts'])).total_seconds()<86400:
            return json.loads(cached['payload'])
        if not row:return {'error':'SEC 기업 목록 수집 후 조회 가능'}
        cik=row['cik'];obj={'symbol':symbol,'name':row['name'],'exchange':row['exchange'],'cik':cik,'source':'SEC EDGAR','as_of':now()}
        errs=[]
        try:obj['facts']=intelligence.latest_facts(request('https://data.sec.gov/api/xbrl/companyfacts/CIK'+cik+'.json'))
        except Exception as e:errs.append('XBRL '+type(e).__name__)
        time.sleep(.15)
        try:obj['filings']=intelligence.submissions(request('https://data.sec.gov/submissions/CIK'+cik+'.json'))
        except Exception as e:errs.append('Submissions '+type(e).__name__)
        if errs:obj['errors']=errs
        if 'facts' in obj or 'filings' in obj:
            with connect() as c:c.execute('INSERT OR REPLACE INTO company_cache VALUES(?,?,?)',(symbol,now(),json.dumps(obj,ensure_ascii=False)))
        elif cached:return {**json.loads(cached['payload']),'stale':True,'errors':errs}
        return obj
def macro_refresh():
    # FRED API explicitly requires a key; keep disabled if absent.
    key=CONFIG.get('fred_key') or os.getenv('HERMES_FRED_KEY','')
    if not key: status('FRED 거시경제','key_required');return
    if STATE.get('macro_day')==dt.date.today().isoformat():return
    ok=0
    for sid,(name,unit) in intelligence.MACRO.items():
        try:
            r=request('https://api.stlouisfed.org/fred/series/observations',{'series_id':sid,'api_key':key,'file_type':'json','sort_order':'desc','limit':100})
            obs=[{'day':v['date'],'value':float(v['value'])} for v in r.get('observations',[]) if v.get('value') not in ('.',None)]
            if not obs:continue
            payload={'id':sid,'name':name,'unit':unit,'observations':list(reversed(obs)),'source':'FRED','url':'https://fred.stlouisfed.org/series/'+sid,'retrieved':now()}
            with connect() as c:c.execute('INSERT OR REPLACE INTO macro VALUES(?,?,?)',(sid,now(),json.dumps(payload,ensure_ascii=False)))
            ok+=1
        except Exception: pass
        time.sleep(.15)
    if ok==len(intelligence.MACRO):STATE['macro_day']=dt.date.today().isoformat()
    status('FRED 거시경제','ok' if ok==len(intelligence.MACRO) else ('partial' if ok else 'error'),f'{ok}/{len(intelligence.MACRO)}')
def import_bars(filename):
    rows=intelligence.parse_csv(Path(filename).read_text(encoding='utf-8-sig'))
    with connect() as c:
        c.executemany('INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?)',rows)
        for symbol in sorted(set(r[0] for r in rows)):
            b=c.execute('SELECT * FROM bars WHERE symbol=? ORDER BY day DESC LIMIT 2',(symbol,)).fetchall()
            if len(b)<2:continue
            a,p=b
            existing=c.execute('SELECT ts FROM quotes WHERE symbol=?',(symbol,)).fetchone()
            if existing and existing['ts'][:10]>a['day']:continue
            c.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?,?,?,?,?)',(symbol,a['close'],p['close'],a['open'],a['high'],a['low'],a['volume'],a['day'],'CSV import (EOD, date only)'))
    return len(rows)
def refresh():
    with LOCK:
        if STATE['running']:return
        STATE['running']=True
    try:
        with connect() as c: count=c.execute('SELECT COUNT(*) FROM bars').fetchone()[0]
        hist=not count or not STATE.get('history_day') or STATE['history_day']!=dt.date.today().isoformat()
        with ThreadPoolExecutor(max_workers=6) as ex:
            jobs=[ex.submit(alpaca,hist),ex.submit(social),ex.submit(refresh_directory),ex.submit(macro_refresh)]+[ex.submit(feed,f) for f in CONFIG['feeds']]
            for j in jobs:
                try:j.result()
                except Exception:pass
        STATE['history_day']=dt.date.today().isoformat()
        with connect() as c:
            c.execute('DELETE FROM snapshots WHERE ts < ?',((dt.datetime.now(UTC)-dt.timedelta(days=30)).isoformat(),))
    finally:
        with LOCK: STATE.update(running=False,checked=now())
def dashboard():
    with connect() as c:
        q=[dict(r) for r in c.execute('SELECT * FROM quotes')]
        bars={}
        for r in c.execute('SELECT * FROM bars ORDER BY day'):bars.setdefault(r['symbol'],[]).append(dict(r))
        news=[dict(r) for r in c.execute('SELECT * FROM news ORDER BY ts DESC LIMIT 600')]; radar_news=[dict(r) for r in c.execute('SELECT * FROM news WHERE ts>=? ORDER BY ts DESC',((dt.datetime.now(UTC)-dt.timedelta(days=8)).isoformat(),))]
        macro=[json.loads(r[0]) for r in c.execute('SELECT payload FROM macro')]
        directory_count=c.execute('SELECT COUNT(*) FROM directory').fetchone()[0]
        events=[dict(r) for r in c.execute('SELECT * FROM events ORDER BY ts DESC LIMIT 150')]
        replay=[r[0] for r in c.execute('SELECT ts FROM snapshots ORDER BY ts DESC LIMIT 100')]
    for row in q:
        b=bars.get(row['symbol'],[]);prior=[v for v in b if v['day']<row['ts'][:10]]
        vols=[v['volume'] for v in prior[-5:] if v['volume']]
        row['change']=(row['price']/row['prev']-1)*100
        row['dollar_volume']=row['price']*(row['volume'] or 0)
        row['rvol']=(row['volume']/ (sum(vols)/len(vols))) if vols and row['volume'] else None
        row['breakout']=len(prior)>=20 and row['price']>max(v['high'] for v in prior[-20:])
        row['history']=b[-45:]
    for n in news+radar_news:n['symbols']=json.loads(n['symbols']);n['topics']=intelligence.classify(n['title'])
    radar=intelligence.news_radar(radar_news)
    return {'version':'0.2.0','mode':'live','quotes':q,'themes':THEMES,'etfs':ETF,'news':news,'events':events,'bars':bars,'replay':replay,'state':STATE,'coverage':len(SYMBOLS),'directory_count':directory_count,'macro':macro,'radar':radar,'generated':now()}
class Handler(BaseHTTPRequestHandler):
    def send(self,obj,status=200):
        b=json.dumps(obj,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
    def do_GET(self):
        p=urllib.parse.urlparse(self.path)
        if p.path=='/api/dashboard':return self.send(dashboard())
        if p.path=='/api/company':
            sym=urllib.parse.parse_qs(p.query).get('symbol',[''])[0].upper()
            return self.send(company_lookup(sym))
        if p.path=='/api/directory':
            query=urllib.parse.parse_qs(p.query).get('q',[''])[0].strip()[:80].upper()
            if not query:return self.send([])
            with connect() as c:
                rs=c.execute('SELECT * FROM directory WHERE symbol LIKE ? OR UPPER(name) LIKE ? ORDER BY CASE WHEN symbol=? THEN 0 ELSE 1 END,symbol LIMIT 70',(query+'%','%'+query+'%',query)).fetchall()
            return self.send([dict(r) for r in rs])
        if p.path=='/api/replay':
            stamp=urllib.parse.parse_qs(p.query).get('ts',[''])[0]
            with connect() as c:r=c.execute('SELECT payload FROM snapshots WHERE ts=?',(stamp,)).fetchone()
            return self.send(json.loads(r[0]) if r else [],200 if r else 404)
        if p.path=='/api/health':return self.send({'ok':True,'state':STATE})
        if p.path in ('/','/index.html','/app.js','/style.css'):
            fn={'/':'index.html'}.get(p.path,p.path[1:]);b=(ROOT/'web'/fn).read_bytes()
            self.send_response(200);self.send_header('Content-Type',{'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}[fn.split('.')[-1]]);self.end_headers();self.wfile.write(b);return
        self.send({'error':'not found'},404)
    def do_POST(self):
        if self.path=='/api/refresh':
            threading.Thread(target=refresh,daemon=True).start();return self.send({'accepted':True},202)
        self.send({'error':'not found'},404)
def run():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=7310);p.add_argument('--no-fetch',action='store_true');p.add_argument('--open',action='store_true');p.add_argument('--import-csv');a=p.parse_args();init()
    if a.import_csv:
        print('Imported',import_bars(a.import_csv),'rows');return
    def worker():
        while True:refresh();time.sleep(max(60,CONFIG['refresh_seconds']))
    if not a.no_fetch:threading.Thread(target=worker,daemon=True).start()
    httpd=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    print(f'Hermes: http://127.0.0.1:{a.port}',flush=True)
    if a.open:
        import webbrowser
        threading.Timer(0.5,lambda:webbrowser.open(f'http://127.0.0.1:{a.port}')).start()
    httpd.serve_forever()
if __name__=='__main__':run()
