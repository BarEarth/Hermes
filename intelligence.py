"""Public-source enrichment, deterministic headline analytics and validated CSV import."""
import csv, datetime as dt, json, math, re, io, urllib.parse
from collections import Counter, defaultdict
UTC=dt.timezone.utc
FACTS={
 'Revenue':(['RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet'],'USD',True),
 'Net Income':(['NetIncomeLoss','ProfitLoss'],'USD',True),
 'Operating Income':(['OperatingIncomeLoss'],'USD',True),
 'Gross Profit':(['GrossProfit'],'USD',True),
 'EPS diluted':(['EarningsPerShareDiluted'],'USD/shares',True),
 'Cash':(['CashAndCashEquivalentsAtCarryingValue'],'USD',False),
 'Assets':(['Assets'],'USD',False),
 'Liabilities':(['Liabilities'],'USD',False),
 'Equity':(['StockholdersEquity'],'USD',False),
 'Shares outstanding':(['EntityCommonStockSharesOutstanding','CommonStockSharesOutstanding'],'shares',False)
}
MACRO={'DGS10':('미국 10년 국채금리','%'),'DGS2':('미국 2년 국채금리','%'),'FEDFUNDS':('연방기금금리','%'),'CPIAUCSL':('소비자물가지수','index'),'UNRATE':('실업률','%'),'PAYEMS':('비농업 고용','천명'),'INDPRO':('산업생산','index'),'VIXCLS':('VIX','index'),'DCOILWTICO':('WTI','USD/bbl'),'DTWEXBGS':('광의 달러 지수','index'),'WALCL':('연준 총자산','백만 USD'),'RRPONTSYD':('역레포','십억 USD')}
KEYWORDS={'실적':['earnings','revenue','guidance','quarterly results','profit','eps'], '반도체·AI':['semiconductor','artificial intelligence','ai chip','gpu','hbm','datacenter','data center'], '금리·거시':['federal reserve','interest rate','inflation','cpi','payroll','treasury','fomc'], '인수합병':['acquisition','merger','takeover','buyout'], '규제·공시':['sec filing','investigation','regulation','antitrust','8-k','10-k','10-q'], '자금조달':['offering','convertible','financing','share issuance','capital raise'], '전력·에너지':['power grid','nuclear','natural gas','electricity','fuel cell','oil'], '제품·계약':['launch','contract','partnership','order','approval'], '위험':['bankruptcy','default','recall','cyberattack','lawsuit','downgrade']}
def parse_time(s):
    try:
        t=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
        return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    except (ValueError,AttributeError):return None
def infer_symbols(title,symbols,names=None):
    universe=set(symbols); found=set(re.findall(r'\$([A-Z][A-Z0-9.\-]{0,9})\b',title.upper()))&universe
    found |= set(re.findall(r'\b(?:NASDAQ|NYSE|AMEX)\s*:\s*([A-Z][A-Z0-9.\-]{0,9})\b',title,re.I))&universe
    # Avoid interpreting common words such as AI, ON, NOW as ticker without an explicit marker.
    for sym,name in (names or {}).items():
        name=re.sub(r'\s+(incorporated|inc|corp|corporation|ltd|plc|llc|company)\.?$','',name.lower()).strip()
        if len(name)>=5 and re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',title.lower()):found.add(sym)
    return sorted(found)
def classify(title):
    low=title.lower(); return [k for k,terms in KEYWORDS.items() if any(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',low) for term in terms)]
def news_radar(news,now=None):
    now=now or dt.datetime.now(UTC);cur=defaultdict(set);old=defaultdict(set);topics=Counter();sources=Counter();latest={}
    for n in news:
        t=parse_time(n.get('ts')); n['topics']=classify(n.get('title',''))
        if not t:continue
        age=(now-t).total_seconds()/86400
        if not 0<=age<=8:continue
        ident=n.get('id') or n.get('url') or n.get('title')
        if age<=1:
            topics.update(n['topics']);sources[n.get('source','Unknown')]+=1
        for sym in set(n.get('symbols') or []):
            (cur if age<=1 else old)[sym].add(ident)
            if age<=1 and (sym not in latest or t>latest[sym][0]):latest[sym]=(t,n.get('title',''))
    ranks=[]
    for sym,ids in cur.items():
        baseline=len(old[sym])/7; ranks.append({'symbol':sym,'mentions':len(ids),'baseline':round(baseline,2),'ratio':round(len(ids)/baseline,2) if baseline else None,'headline':latest[sym][1]})
    return {'ranks':sorted(ranks,key=lambda r:(-r['mentions'],-(r['ratio'] or 0),r['symbol'])),'topics':topics.most_common(),'sources':sources.most_common()}
def parse_directory(payload):
    fields=payload['fields'];data=[]
    for row in payload['data']:
        a=dict(zip(fields,row));s=str(a.get('ticker','')).upper()
        if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,11}',s):continue
        if str(a.get('exchange','')).upper() not in {'NASDAQ','NYSE','NYSE AMERICAN','NYSE ARCA','CBOE','NYSE MKT'}:continue
        data.append({'symbol':s,'cik':str(a['cik']).zfill(10),'name':a.get('name',''),'exchange':a.get('exchange','')})
    return data
def latest_facts(payload):
    us=payload.get('facts',{}).get('us-gaap',{});dei=payload.get('facts',{}).get('dei',{})
    out={}
    for label,(tags,unit,duration) in FACTS.items():
        candidates=[]
        for tag in tags:
            for x in (us.get(tag) or dei.get(tag) or {}).get('units',{}).get(unit,[]):
                if x.get('form') not in {'10-K','10-Q','20-F','40-F','10-K/A','10-Q/A'} or not x.get('end') or not x.get('filed'):continue
                if duration:
                    try: days=(dt.date.fromisoformat(x['end'])-dt.date.fromisoformat(x['start'])).days
                    except (KeyError,ValueError):continue
                    # Use fiscal-year observations only, not mixed quarter/YTD data.
                    if not 330<=days<=390:continue
                if not isinstance(x.get('val'),(float,int)) or not math.isfinite(x['val']):continue
                candidates.append({**x,'tag':tag,'unit':unit,'period':'annual' if duration else 'instant'})
        if candidates:
            x=max(candidates,key=lambda r:(r['end'],r['filed'], -tags.index(r['tag'])));out[label]={k:x[k] for k in ('val','end','filed','form','tag','unit','period')}
    return out
def submissions(payload):
    r=payload.get('filings',{}).get('recent',{});out=[]
    for i,form in enumerate(r.get('form',[])[:100]):
        if form not in {'10-K','10-Q','8-K','20-F','6-K','4','S-3','424B5','10-K/A','10-Q/A'}:continue
        try:
            accession=r['accessionNumber'][i];doc=r['primaryDocument'][i];cik=int(payload['cik']);date=r['filingDate'][i]
            if not re.fullmatch(r'[0-9-]+',accession) or not doc:continue
            url=f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-","")}/{urllib.parse.quote(doc,safe="")}'
            out.append({'form':form,'date':date,'url':url})
        except (KeyError,IndexError,ValueError,TypeError):continue
    return out[:25]
def parse_csv(content):
    rows=[];reader=csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
    if not {'symbol','date','open','high','low','close','volume'}.issubset(reader.fieldnames or []):raise ValueError('CSV columns: symbol,date,open,high,low,close,volume')
    for n,r in enumerate(reader,2):
        try:
            s=r['symbol'].strip().upper();date=dt.date.fromisoformat(r['date']).isoformat();o,h,l,c,v=map(float,(r['open'],r['high'],r['low'],r['close'],r['volume']))
            if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,11}',s) or not all(map(math.isfinite,(o,h,l,c,v))) or min(o,h,l,c)<=0 or v<0 or h<max(o,c,l) or l>min(o,c,h):raise ValueError()
            rows.append((s,date,o,h,l,c,v))
        except (ValueError,TypeError,AttributeError):raise ValueError(f'Invalid row {n}') from None
    if not rows:raise ValueError('No rows')
    return rows
