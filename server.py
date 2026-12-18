"""Hermes local research terminal. Python 3.10+, stdlib only."""
import intelligence, quant, operations, publicfeeds
import secrets, tempfile
import urllib.error, random, gzip
import csv, datetime as dt, hashlib, json, os, re, sqlite3, threading, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'; DATA.mkdir(exist_ok=True)
CONFIG=json.loads((ROOT/'config.example.json').read_text(encoding='utf-8'))
if (ROOT/'config.json').exists(): CONFIG.update(json.loads((ROOT/'config.json').read_text(encoding='utf-8')))
PRIVATE=Path(os.getenv('HERMES_PRIVATE_DIR',str(Path.home()/'.hermes')))
PRIVATE_FILE=PRIVATE/'settings.json'
if PRIVATE_FILE.exists(): CONFIG.update(json.loads(PRIVATE_FILE.read_text(encoding='utf-8')))
CONFIG.pop('x_bearer',None);CONFIG.pop('x_query',None)
SETTINGS_TOKEN=secrets.token_urlsafe(32)
for k in ('alpaca_key','alpaca_secret','reddit_token','instagram_token'):
    CONFIG[k]=os.getenv('HERMES_'+k.upper(),CONFIG[k])
THEMES=json.loads((ROOT/'universe.json').read_text(encoding='utf-8'))
ETF='SPY QQQ DIA IWM VTI XLK XLF XLE XLU XLI XLY XLP XLV XLB XLC XLRE SMH SOXX XBI ARKK TLT GLD SLV USO HYG'.split()
SYMBOLS=sorted(set(' '.join(THEMES.values()).split()+ETF+CONFIG['additional_symbols']))
DB=DATA/'hermes.sqlite'; SEC_LOCK=threading.Lock(); LOCK=threading.Lock(); STATE={'running':False,'checked':None,'sources':{}}
UTC=dt.timezone.utc
def now(): return dt.datetime.now(UTC).isoformat()
def connect():
    c=sqlite3.connect(DB,timeout=20);c.row_factory=sqlite3.Row;c.execute('PRAGMA busy_timeout=20000');return c
def init():
    with connect() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS quotes(symbol TEXT PRIMARY KEY, price REAL, prev REAL, open REAL, high REAL, low REAL, volume REAL, ts TEXT, source TEXT);
        CREATE TABLE IF NOT EXISTS bars(symbol TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(symbol,day));
        CREATE TABLE IF NOT EXISTS news(id TEXT PRIMARY KEY, source TEXT, category TEXT, title TEXT, url TEXT, ts TEXT, symbols TEXT);
        CREATE TABLE IF NOT EXISTS news_meta(id TEXT PRIMARY KEY,time_type TEXT,observed_at TEXT);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, symbol TEXT, ts TEXT, kind TEXT, change REAL, price REAL);
        CREATE TABLE IF NOT EXISTS snapshots(ts TEXT PRIMARY KEY, payload TEXT);
        CREATE TABLE IF NOT EXISTS directory(symbol TEXT PRIMARY KEY,cik TEXT,name TEXT,exchange TEXT);
        CREATE TABLE IF NOT EXISTS company_cache(symbol TEXT PRIMARY KEY,ts TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS macro(id TEXT PRIMARY KEY,ts TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS last_trades(symbol TEXT PRIMARY KEY,price REAL,ts TEXT,source TEXT);
        CREATE TABLE IF NOT EXISTS assets(symbol TEXT PRIMARY KEY,name TEXT,exchange TEXT,tradable INTEGER);
        CREATE TABLE IF NOT EXISTS economic_events(id TEXT PRIMARY KEY,payload TEXT);
        CREATE TABLE IF NOT EXISTS observations(symbol TEXT PRIMARY KEY, collected TEXT, trade_ts TEXT, source TEXT);
        CREATE TABLE IF NOT EXISTS bar_sources(symbol TEXT,day TEXT,source TEXT,PRIMARY KEY(symbol,day));
        CREATE TABLE IF NOT EXISTS source_history(id INTEGER PRIMARY KEY, source TEXT, state TEXT, detail TEXT, checked TEXT);
        CREATE INDEX IF NOT EXISTS news_ts_idx ON news(ts);
        CREATE INDEX IF NOT EXISTS bars_day_idx ON bars(day);
        CREATE INDEX IF NOT EXISTS source_history_checked_idx ON source_history(checked);""")
def request(url,params=None,headers=None,raw=False):
    if params: url+=('?' if '?' in url else '&')+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={'User-Agent':CONFIG['user_agent'],**(headers or {})})
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=12) as r:
                b=r.read(15_000_001)
            if len(b)>15_000_000:raise ValueError('response exceeds safety bound')
            return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code not in {429,500,502,503,504} or i==2:raise
            retry=e.headers.get('Retry-After','')
            wait=min(30,int(retry)) if retry.isdigit() else (2**i+random.random())
            time.sleep(wait)
        except (urllib.error.URLError,TimeoutError):
            if i==2:raise
            time.sleep(2**i+random.random())
def status(name,state,detail=''):
    stamp=now()
    with LOCK: STATE['sources'][name]={'state':state,'detail':detail,'checked':stamp}
    try:
        with connect() as c:c.execute('INSERT INTO source_history(source,state,detail,checked) VALUES(?,?,?,?)',(name,state,detail,stamp))
    except sqlite3.Error:pass
def safe_url(u): return u if urllib.parse.urlparse(u).scheme in ('http','https') else ''
def insert_news(source,category,title,url,ts,symbols=None,time_type='publication'):
    url=safe_url(url or ''); title=' '.join((title or '').split())[:500]
    if not url or not title: return
    if not symbols:
        with connect() as c: dirs=c.execute('SELECT symbol,name FROM directory WHERE symbol IN ('+','.join('?' for _ in SYMBOLS)+')',SYMBOLS).fetchall() if len(SYMBOLS)<900 else []
        symbols=intelligence.infer_symbols(title,SYMBOLS,{r['symbol']:r['name'] for r in dirs})
    stamp=intelligence.parse_time(ts); ts=stamp.isoformat() if stamp else None
    nid=hashlib.sha256(url.encode()).hexdigest()[:24]
    with connect() as c:
        existing=c.execute('SELECT n.id,m.time_type FROM news n LEFT JOIN news_meta m ON n.id=m.id WHERE n.id=?',(nid,)).fetchone()
        if time_type=='detected' and existing and existing['time_type']!='detected':return
        c.execute('INSERT OR REPLACE INTO news VALUES(?,?,?,?,?,?,?)',(nid,source,category,title,url,ts,json.dumps(symbols)))
        c.execute('INSERT OR REPLACE INTO news_meta VALUES(?,?,?)',(nid,time_type,now()))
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
SECRET_KEYS=('alpaca_key','alpaca_secret','reddit_token','instagram_token','fred_key')
def settings_view():
    return {'credentials':{k:bool(CONFIG.get(k) or os.getenv('HERMES_'+k.upper())) for k in SECRET_KEYS},'scope':CONFIG.get('scope','curated'),'extra_batch':CONFIG.get('extra_batch',240),'alpaca_feed':CONFIG.get('alpaca_feed','iex'),'alpaca_account':CONFIG.get('alpaca_account','paper'),'fred_public_csv':CONFIG.get('fred_public_csv',True),'public_sources':CONFIG.get('public_sources',{}),'session_token':SETTINGS_TOKEN,'note':'Secrets saved outside project folder; restart not required'}
def save_settings(payload):
    if not secrets.compare_digest(str(payload.get('token','')),SETTINGS_TOKEN):raise PermissionError()
    scope=payload.get('scope','curated');feed=payload.get('alpaca_feed','iex');account=payload.get('alpaca_account','paper')
    if scope not in ('curated','market') or feed not in ('iex','sip','delayed_sip') or account not in ('paper','live'):raise ValueError()
    batch=int(payload.get('extra_batch',240))
    if not 40<=batch<=1000:raise ValueError()
    # Do not apply changes during in-flight collection.
    with LOCK:
        if STATE['running']:raise RuntimeError('collection in progress')
        prev=json.loads(PRIVATE_FILE.read_text(encoding='utf-8')) if PRIVATE_FILE.exists() else {}
        prev.pop('x_bearer',None);prev.pop('x_query',None)
        new={**prev,'scope':scope,'extra_batch':batch,'alpaca_feed':feed,'alpaca_account':account,'fred_public_csv':bool(payload.get('fred_public_csv',True))}
        if isinstance(payload.get('public_sources'),dict):
            new['public_sources']={k:bool(payload['public_sources'].get(k,True)) for k in ('bluesky','mastodon','hackernews','gdelt')}
        for k in SECRET_KEYS:
            v=payload.get(k)
            if isinstance(v,str) and v.strip() and len(v)<4000:new[k]=v.strip()
            if k in payload.get('clear',[]):new[k]=''
        PRIVATE.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(prefix='.settings-',dir=PRIVATE)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(new,f,ensure_ascii=False,indent=2)
            os.replace(tmp,PRIVATE_FILE)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        CONFIG.update(new)
        for k in SECRET_KEYS:
            if 'HERMES_'+k.upper() in os.environ:CONFIG[k]=os.environ['HERMES_'+k.upper()]
        for k in ('history_day','history_attempt','assets_day','macro_day','public_attempt'):STATE.pop(k,None)
    return settings_view()
def assets_refresh(headers):
    if not all(headers.values()):status('Alpaca 전체 종목 목록','key_required');return
    if STATE.get('assets_day')==dt.date.today().isoformat():return
    try:
        base='https://paper-api.alpaca.markets' if CONFIG.get('alpaca_account','paper')=='paper' else 'https://api.alpaca.markets'
        arr=request(base+'/v2/assets',{'status':'active','asset_class':'us_equity'},headers)
        rows=operations.active_assets(arr)
        if not rows:raise ValueError('empty')
        with connect() as c:
            c.execute('DELETE FROM assets')
            c.executemany('INSERT INTO assets VALUES(?,?,?,?)',[(a['symbol'],a['name'],a['exchange'],int(a['tradable'])) for a in rows])
        STATE['assets_day']=dt.date.today().isoformat()
        status('Alpaca 전체 종목 목록','ok',str(len(rows))+' active listed securities')
    except Exception as e:status('Alpaca 전체 종목 목록','error',type(e).__name__)
def market_clock(headers):
    base='https://paper-api.alpaca.markets' if CONFIG.get('alpaca_account','paper')=='paper' else 'https://api.alpaca.markets'
    try:
        c=request(base+'/v2/clock',headers=headers);STATE['market_clock']={k:c.get(k) for k in ('timestamp','is_open','next_open','next_close')}
        if STATE.get('market_calendar_day')!=dt.date.today().isoformat():
            rows=request(base+'/v2/calendar',{'start':(dt.date.today()-dt.timedelta(days=7)).isoformat(),'end':(dt.date.today()+dt.timedelta(days=14)).isoformat()},headers)
            STATE['market_calendar']=[{k:r.get(k) for k in ('date','open','close')} for r in rows]
            STATE['market_calendar_day']=dt.date.today().isoformat()
        status('Alpaca 거래 시간','ok')
    except Exception as e:status('Alpaca 거래 시간','error',type(e).__name__)
def calendar_refresh():
    if STATE.get('calendar_day')==dt.date.today().isoformat():return
    try:
        events=operations.parse_ics(request('https://www.bls.gov/schedule/news_release/bls.ics',raw=True).decode('utf-8','replace'))
        if not events:raise ValueError('empty BLS calendar')
        with connect() as c:
            c.execute('DELETE FROM economic_events')
            c.executemany('INSERT OR REPLACE INTO economic_events VALUES(?,?)',[(hashlib.sha256((e.get('id','')+e['start']+e['title']).encode()).hexdigest(),json.dumps({**e,'source':'BLS','url':e.get('url','https://www.bls.gov/schedule/')},ensure_ascii=False)) for e in events])
        STATE['calendar_day']=dt.date.today().isoformat()
        status('BLS 경제 일정','ok',str(len(events))+' scheduled releases')
    except Exception as e:status('BLS 경제 일정','error',type(e).__name__)
def alpaca(hist=False):
    h={'APCA-API-KEY-ID':CONFIG['alpaca_key'],'APCA-API-SECRET-KEY':CONFIG['alpaca_secret']}
    if not all(h.values()):
        status('Alpaca 시세','key_required','config.json 또는 환경변수 설정');status('Alpaca News','key_required');return
    feedname=CONFIG['alpaca_feed']
    assets_refresh(h)
    market_clock(h)
    with connect() as c:listed=[r[0] for r in c.execute('SELECT symbol FROM assets')]
    core=set(SYMBOLS)
    # Exclude symbols that provider marks unavailable only if a verified asset list exists.
    if listed:core &= set(listed)
    if not core:core=set(SYMBOLS)
    scope=CONFIG.get('scope','curated')
    targets,offset=operations.rotating_batch(core,listed if scope=='market' else [],STATE.get('market_offset',0),int(CONFIG.get('extra_batch',240)))
    STATE.update(market_offset=offset,market_scope=scope,cycle_size=len(targets),asset_count=len(listed))
    total=0;failed=0;hist_fail=0;history_rows=0
    src='Alpaca '+feedname
    for offset in range(0,len(targets),80):
        syms=targets[offset:offset+80]
        try:
            result=request('https://data.alpaca.markets/v2/stocks/snapshots',{'symbols':','.join(syms),'feed':feedname},h)
            with connect() as c:
                for symbol,v in result.items():
                    day=v.get('dailyBar') or {};prev=v.get('prevDailyBar') or {};trade=v.get('latestTrade') or {}
                    price=day.get('c');pc=prev.get('c');stamp=day.get('t')
                    if not price or not pc or not stamp or price<=0 or pc<=0:continue
                    old=c.execute('SELECT ts FROM quotes WHERE symbol=?',(symbol,)).fetchone()
                    if old and old['ts'][:10]>stamp[:10]:continue
                    c.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?,?,?,?,?)',(symbol,price,pc,day.get('o'),day.get('h'),day.get('l'),day.get('v'),stamp,src))
                    c.execute('INSERT OR REPLACE INTO observations VALUES(?,?,?,?)',(symbol,now(),trade.get('t'),src))
                    if isinstance(trade.get('p'),(int,float)) and trade['p']>0 and trade.get('t'):
                        c.execute('INSERT OR REPLACE INTO last_trades VALUES(?,?,?,?)',(symbol,trade['p'],trade['t'],src))
                    ch=(price/pc-1)*100
                    if abs(ch)>=10:
                        kind='급등 10%+' if ch>=10 else '급락 -10%'
                        c.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?)',(stamp[:10]+symbol+kind,symbol,now(),kind,ch,price))
                    total+=1
        except Exception:failed+=1
        if hist and set(syms)&core:
            try:
                params={'symbols':','.join(sorted(set(syms)&core)),'timeframe':'1Day','start':(dt.date.today()-dt.timedelta(days=CONFIG['history_days'])).isoformat(),'feed':feedname,'limit':10000,'adjustment':'split'}
                for _ in range(20):
                    r=request('https://data.alpaca.markets/v2/stocks/bars',params,h)
                    with connect() as c:
                        for symbol,rows in r.get('bars',{}).items():
                            vals=[(symbol,b['t'][:10],b['o'],b['h'],b['l'],b['c'],b['v']) for b in rows]
                            c.executemany('INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?)',vals)
                            c.executemany('INSERT OR REPLACE INTO bar_sources VALUES(?,?,?)',[(x[0],x[1],src) for x in vals])
                            history_rows+=len(vals)
                    if not r.get('next_page_token'):break
                    params['page_token']=r['next_page_token']
                else:hist_fail+=1
            except Exception:hist_fail+=1
    status('Alpaca 시세','ok' if total==len(targets) and not failed else ('partial' if total else 'error'),f'{total}/{len(targets)} · {feedname} · 실패 배치 {failed}')
    if hist:
        if not hist_fail and history_rows:STATE['history_day']=dt.date.today().isoformat()
        status('Alpaca 일봉','ok' if not hist_fail and history_rows else ('partial' if history_rows else 'error'),f'{history_rows} rows · 실패 배치 {hist_fail}')
    if total:
        with connect() as c:
            rows=[dict(r) for r in c.execute('SELECT * FROM quotes')]
            c.execute('INSERT OR REPLACE INTO snapshots VALUES(?,?)',(now(),json.dumps(rows)))
    try:
        r=request('https://data.alpaca.markets/v1beta1/news',{'limit':50,'sort':'desc'},h)
        for n in r.get('news',[]): insert_news(n.get('source','Alpaca'),'뉴스',n.get('headline'),n.get('url'),n.get('created_at'),n.get('symbols'))
        status('Alpaca News','ok')
    except Exception as e: status('Alpaca News','error',type(e).__name__)
def public_collect():
    # Slow cadence independent of stock quote polling. Each provider can fail independently.
    if time.monotonic()-STATE.get('public_attempt',-4000)<max(300,int(CONFIG.get('public_refresh_seconds',900))):return
    STATE['public_attempt']=time.monotonic()
    def provider(name,parser,queries):
        ok=0;failed=0;count=0;err=''
        for url,params in queries:
            try:
                data=request(url,params)
                for record in parser(data):
                    insert_news(**record);count+=1
                ok+=1
            except Exception as e:
                failed+=1;err=type(e).__name__
                # Permission denied / throttling: do not spam alternate queries.
                if isinstance(e,urllib.error.HTTPError) and e.code in (401,403,429):break
            if name=='GDELT':time.sleep(6)
        state='ok' if ok and not failed else ('partial' if ok else ('error' if failed else 'waiting'))
        status(name,state,f'{ok}/{len(queries)} queries · {count} records · {err}')
    enabled=CONFIG.get('public_sources',{})
    for k,n in (('bluesky','Bluesky'),('mastodon','Mastodon'),('hackernews','Hacker News'),('gdelt','GDELT')):
        if not enabled.get(k,True):status(n,'disabled','user setting')
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda item:provider(*item),publicfeeds.tasks(CONFIG)))
def social():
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
    if not key and not CONFIG.get('fred_public_csv',True): status('FRED 거시경제','key_required');return
    if STATE.get('macro_day')==dt.date.today().isoformat() or time.monotonic()-STATE.get('macro_attempt',-2000)<1800:return
    STATE['macro_attempt']=time.monotonic()
    ok=0;errors=0
    for sid,(name,unit) in intelligence.MACRO.items():
        try:
            if key:
                r=request('https://api.stlouisfed.org/fred/series/observations',{'series_id':sid,'api_key':key,'file_type':'json','sort_order':'desc','limit':100})
                obs=list(reversed([{'day':v['date'],'value':float(v['value'])} for v in r.get('observations',[]) if v.get('value') not in ('.',None)]))
            else:
                raw=request('https://fred.stlouisfed.org/graph/fredgraph.csv',{'id':sid,'cosd':(dt.date.today()-dt.timedelta(days=3650)).isoformat()},raw=True)
                obs=operations.fred_csv(raw.decode('utf-8','replace'),sid)[-100:]
            if not obs:continue
            payload={'id':sid,'name':name,'unit':unit,'observations':obs,'source':'FRED','url':'https://fred.stlouisfed.org/series/'+sid,'retrieved':now()}
            with connect() as c:c.execute('INSERT OR REPLACE INTO macro VALUES(?,?,?)',(sid,now(),json.dumps(payload,ensure_ascii=False)))
            ok+=1
        except Exception:
            errors+=1
            if errors>=3 and ok==0:break
        time.sleep(.15)
    if ok==len(intelligence.MACRO):STATE['macro_day']=dt.date.today().isoformat()
    status('FRED 거시경제','ok' if ok==len(intelligence.MACRO) else ('partial' if ok else 'error'),f'{ok}/{len(intelligence.MACRO)}')
def import_bars(filename):
    rows=intelligence.parse_csv(Path(filename).read_text(encoding='utf-8-sig'))
    with connect() as c:
        c.executemany('INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?)',rows)
        c.executemany('INSERT OR REPLACE INTO bar_sources VALUES(?,?,?)',[(r[0],r[1],'CSV import') for r in rows])
        for symbol in sorted(set(r[0] for r in rows)):
            b=c.execute('SELECT * FROM bars WHERE symbol=? ORDER BY day DESC LIMIT 2',(symbol,)).fetchall()
            if len(b)<2:continue
            a,p=b
            existing=c.execute('SELECT ts FROM quotes WHERE symbol=?',(symbol,)).fetchone()
            if existing and existing['ts'][:10]>a['day']:continue
            c.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?,?,?,?,?)',(symbol,a['close'],p['close'],a['open'],a['high'],a['low'],a['volume'],a['day'],'CSV import (EOD, date only)'))
            c.execute('INSERT OR REPLACE INTO observations VALUES(?,?,?,?)',(symbol,now(),None,'CSV import'))
    return len(rows)
def refresh():
    with LOCK:
        if STATE['running']:return
        STATE['running']=True
    try:
        with connect() as c: count=c.execute('SELECT COUNT(*) FROM bars').fetchone()[0]
        hist=(not count or STATE.get('history_day')!=dt.date.today().isoformat()) and (time.monotonic()-STATE.get('history_attempt',-3000)>=1800)
        if hist:STATE['history_attempt']=time.monotonic()
        with ThreadPoolExecutor(max_workers=6) as ex:
            jobs=[ex.submit(alpaca,hist),ex.submit(social),ex.submit(public_collect),ex.submit(refresh_directory),ex.submit(macro_refresh),ex.submit(calendar_refresh)]+[ex.submit(feed,f) for f in CONFIG['feeds']]
            for j in jobs:
                try:j.result()
                except Exception:pass
        with connect() as c:
            c.execute('DELETE FROM snapshots WHERE ts < ?',((dt.datetime.now(UTC)-dt.timedelta(days=30)).isoformat(),))
            c.execute('DELETE FROM source_history WHERE checked < ?',((dt.datetime.now(UTC)-dt.timedelta(days=30)).isoformat(),))
    finally:
        with LOCK: STATE.update(running=False,checked=now())
def dashboard():
    with connect() as c:
        q=[dict(r) for r in c.execute('SELECT q.*,o.collected,o.trade_ts FROM quotes q LEFT JOIN observations o ON q.symbol=o.symbol WHERE q.price>0 AND q.prev>0')]
        last_trades={r['symbol']:dict(r) for r in c.execute('SELECT * FROM last_trades')}
        source_history=[dict(r) for r in c.execute("SELECT source,state,detail,checked FROM source_history WHERE source!='X' ORDER BY id DESC LIMIT 200")]
        provenance={}
        for r in c.execute('SELECT symbol,source,COUNT(*) AS n FROM bar_sources GROUP BY symbol,source'):
            provenance.setdefault(r['symbol'],{})[r['source']]=r['n']
        bars={}
        for r in c.execute('SELECT * FROM bars ORDER BY day'):bars.setdefault(r['symbol'],[]).append(dict(r))
        news_sql="SELECT n.*,COALESCE(m.time_type,'publication') AS time_type,m.observed_at FROM news n LEFT JOIN news_meta m ON n.id=m.id WHERE n.source!='X' AND n.source NOT LIKE 'X / %'"
        news=[dict(r) for r in c.execute(news_sql+' ORDER BY n.ts DESC LIMIT 600')]
        radar_news=[dict(r) for r in c.execute(news_sql+' AND n.ts>=? ORDER BY n.ts DESC',((dt.datetime.now(UTC)-dt.timedelta(days=8)).isoformat(),))]
        macro=[json.loads(r[0]) for r in c.execute('SELECT payload FROM macro')]
        directory_count=c.execute('SELECT COUNT(*) FROM directory').fetchone()[0]
        asset_count=c.execute('SELECT COUNT(*) FROM assets').fetchone()[0]
        asset_map={r['symbol']:dict(r) for r in c.execute('SELECT * FROM assets')}
        econ=[json.loads(r[0]) for r in c.execute('SELECT payload FROM economic_events')]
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
        row['technical']=quant.series_metrics(b)
        row['name']=asset_map.get(row['symbol'],{}).get('name','')
        row['exchange']=asset_map.get(row['symbol'],{}).get('exchange','')
        stamp=intelligence.parse_time(row.get('collected'));row['age_seconds']=round((dt.datetime.now(UTC)-stamp).total_seconds()) if stamp else None
        trade=last_trades.get(row['symbol'])
        if trade and trade['source']==row['source']:
            row['last_trade']={**trade,'session':operations.classify_trade(trade['ts'],STATE.get('market_calendar',[])),'vs_daily_close':(trade['price']/row['price']-1)*100}
        else:row['last_trade']=None
        row['bar_sources']=provenance.get(row['symbol'],{})
    for n in news+radar_news:n['symbols']=json.loads(n['symbols']);n['topics']=intelligence.classify(n['title'])
    radar=intelligence.news_radar(radar_news)
    quality=quant.session_quality(q,asset_count if CONFIG.get('scope')=='market' and asset_count else len(SYMBOLS))
    # Mixed or unknown source histories are excluded from additional comparative research.
    research_bars={s:b for s,b in bars.items() if len(provenance.get(s,{}))==1 and sum(provenance[s].values())==len(b)}
    rotation={str(n):operations.rotation(THEMES,research_bars,n) for n in (5,20,60,120,252)}
    impact=operations.headline_study([n for n in news if n.get('time_type')=='publication'],research_bars)
    return {'version':'0.4.1','mode':'live','quotes':q,'themes':THEMES,'etfs':ETF,'news':news,'events':events,'bars':bars,'replay':replay,'state':STATE,'coverage':len(SYMBOLS),'quality':quality,'asset_count':asset_count,'scope':CONFIG.get('scope','curated'),'rotation':rotation,'impact':impact,'economic_events':econ,'source_history':source_history,'directory_count':directory_count,'macro':macro,'radar':radar,'generated':now()}
class Handler(BaseHTTPRequestHandler):
    def send(self,obj,status=200):
        b=json.dumps(obj,ensure_ascii=False).encode()
        compressed=len(b)>100_000 and 'gzip' in self.headers.get('Accept-Encoding','')
        if compressed:b=gzip.compress(b,compresslevel=3)
        self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store')
        if compressed:self.send_header('Content-Encoding','gzip');self.send_header('Vary','Accept-Encoding')
        self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def valid_host(self):
        return self.headers.get('Host','') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
    def do_GET(self):
        if not self.valid_host():return self.send({'error':'invalid host'},403)
        p=urllib.parse.urlparse(self.path)
        if p.path=='/api/dashboard':return self.send(dashboard())
        if p.path=='/api/settings':return self.send(settings_view())
        if p.path=='/api/assets':
            query=urllib.parse.parse_qs(p.query).get('q',[''])[0].strip()[:80].upper()
            if not query:return self.send([])
            with connect() as c:rs=c.execute('SELECT * FROM assets WHERE symbol LIKE ? OR UPPER(name) LIKE ? ORDER BY CASE WHEN symbol=? THEN 0 ELSE 1 END,symbol LIMIT 100',(query+'%','%'+query+'%',query)).fetchall()
            return self.send([dict(r) for r in rs])
        if p.path=='/api/backtest':
            try:
                params=urllib.parse.parse_qs(p.query)
                lookback=int(params.get('lookback',['20'])[0]);hold=int(params.get('hold',['5'])[0]);fee=float(params.get('fee',['10'])[0])
                start=params.get('start',[None])[0];end=params.get('end',[None])[0]
                for v in (start,end):
                    if v:dt.date.fromisoformat(v)
                scope=params.get('symbol',[''])[0].upper()
                with connect() as c:
                    rows=c.execute('SELECT b.*,s.source AS bar_source FROM bars b LEFT JOIN bar_sources s ON b.symbol=s.symbol AND b.day=s.day ORDER BY b.symbol,b.day')
                    data={};mixed=0;unknown=0;provenance={}
                    for r in rows:
                        if r['symbol'] in ETF or (scope and r['symbol']!=scope):continue
                        if (r['bar_source'] or '').startswith('Alpaca') and r['day']>=dt.datetime.now(UTC).date().isoformat():continue
                        data.setdefault(r['symbol'],[]).append(dict(r));provenance.setdefault(r['symbol'],set()).add(r['bar_source'])
                    for symbol in list(data):
                        if len(provenance[symbol])>1:mixed+=1;del data[symbol]
                        elif None in provenance[symbol]:unknown+=1;del data[symbol]
                result=quant.donchian(data,lookback,hold,fee,start,end)
                result.update({'symbols':len(data),'excluded_mixed':mixed,'excluded_unknown':unknown,'returned_trades':min(2000,result['count'])})
                result['trades']=result['trades'][-2000:]
                return self.send(result)
            except (ValueError,TypeError,OverflowError):return self.send({'error':'invalid test parameters'},400)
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
        if not self.valid_host():return self.send({'error':'invalid host'},403)
        origin=self.headers.get('Origin')
        if origin:
            try:
                u=urllib.parse.urlparse(origin)
                if u.scheme!='http' or u.hostname not in ('127.0.0.1','localhost') or u.port!=self.server.server_port:
                    return self.send({'error':'cross-origin denied'},403)
            except ValueError:return self.send({'error':'bad origin'},403)
        if self.path=='/api/settings':
            if not origin:return self.send({'error':'same origin required'},403)
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=30000:return self.send({'error':'invalid length'},413)
                payload=json.loads(self.rfile.read(size))
                return self.send(save_settings(payload))
            except PermissionError:return self.send({'error':'invalid session token'},403)
            except RuntimeError:return self.send({'error':'collection in progress; retry after completion'},409)
            except (ValueError,TypeError,AttributeError):return self.send({'error':'invalid settings'},400)
        if self.path=='/api/import':
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=10_000_000:return self.send({'error':'CSV size limit 10 MB'},413)
                content=self.rfile.read(size).decode('utf-8-sig')
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    file=Path(tmp)/'import.csv';file.write_text(content,encoding='utf-8')
                    n=import_bars(file)
                return self.send({'rows':n})
            except (ValueError,UnicodeError):return self.send({'error':'invalid CSV data; check headers and OHLCV'},400)
        if self.path=='/api/refresh':
            threading.Thread(target=refresh,daemon=True).start();return self.send({'accepted':True},202)
        self.send({'error':'not found'},404)
def run():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=7310);p.add_argument('--no-fetch',action='store_true');p.add_argument('--open',action='store_true');p.add_argument('--import-csv');p.add_argument('--db');p.add_argument('--backup');a=p.parse_args()
    global DB
    if a.db:
        DB=Path(a.db).expanduser().resolve();DB.parent.mkdir(parents=True,exist_ok=True)
    init()
    if a.backup:
        target=Path(a.backup).expanduser().resolve()
        if target.exists():raise SystemExit('Backup destination already exists; will not overwrite')
        target.parent.mkdir(parents=True,exist_ok=True)
        with connect() as source,sqlite3.connect(target) as dest:source.backup(dest)
        print('Database backup:',target);return
    if a.import_csv:
        print('Imported',import_bars(a.import_csv),'rows');return
    def worker():
        while True:
            try:refresh()
            except Exception as e:print('Refresh failed:',type(e).__name__,flush=True)
            time.sleep(max(60,CONFIG['refresh_seconds']))
    if not a.no_fetch:threading.Thread(target=worker,daemon=True).start()
    httpd=None
    for port in range(a.port,min(a.port+21,65536)):
        try:httpd=ThreadingHTTPServer(('127.0.0.1',port),Handler);break
        except OSError:continue
    if httpd is None:raise SystemExit('No available port in requested range')
    port=httpd.server_port
    print(f'Hermes: http://127.0.0.1:{port}',flush=True)
    if a.open:
        import webbrowser
        threading.Timer(0.5,lambda:webbrowser.open(f'http://127.0.0.1:{port}')).start()
    httpd.serve_forever()
if __name__=='__main__':run()
