"""Operational adapters, public calendar parser, and deterministic news/rotation analytics."""
import csv, datetime as dt, io, re, math, statistics, urllib.parse
from collections import defaultdict
UTC=dt.timezone.utc
EXCHANGES={'NYSE','NASDAQ','AMEX','ARCA','NYSEARCA','BATS'}
def active_assets(payload):
    out={}
    for a in payload:
        s=str(a.get('symbol','')).upper()
        if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,11}',s):continue
        if a.get('class')!='us_equity' or a.get('status')!='active' or a.get('exchange') not in EXCHANGES:continue
        out[s]={'symbol':s,'name':str(a.get('name','')),'exchange':a['exchange'],'tradable':bool(a.get('tradable'))}
    return list(out.values())
def rotating_batch(core,universe,offset,count):
    core=sorted(set(core));extra=sorted(set(universe)-set(core))
    if not extra:return core,0
    offset=offset%len(extra);size=min(count,len(extra))
    return core+[extra[(offset+i)%len(extra)] for i in range(size)],(offset+size)%len(extra)
def parse_ics(content):
    """VEVENT only; preserve published timezone, do not invent local offsets."""
    lines=[]
    for line in content.replace('\r\n','\n').split('\n'):
        if line[:1] in (' ','\t') and lines:lines[-1]+=line[1:]
        else:lines.append(line)
    out=[];current=None
    def clean(x):return x.replace('\\n',' ').replace('\\,',',').replace('\\;',';').replace('\\\\','\\').strip()
    for line in lines:
        if line=='BEGIN:VEVENT':current={};continue
        if line=='END:VEVENT':
            if current and current.get('title') and current.get('start'):
                out.append(current)
            current=None;continue
        if current is None or ':' not in line:continue
        prop,val=line.split(':',1);key=prop.split(';')[0]
        if key=='DTSTART':
            match=re.fullmatch(r'(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?',val)
            if match:
                y,m,d,hh,mm,ss,z=match.groups()
                try:
                    start=dt.datetime(int(y),int(m),int(d),int(hh or 0),int(mm or 0),int(ss or 0))
                except ValueError:continue
                current['start']=start.isoformat() if hh else start.date().isoformat()
                tz=re.search(r'TZID=([^;]+)',prop)
                current['timezone']='UTC' if z else (tz.group(1) if tz else ('time zone not supplied' if hh else 'date only'))
        elif key=='SUMMARY':current['title']=clean(val)
        elif key=='UID':current['id']=clean(val)
        elif key=='URL' and urllib.parse.urlparse(val).scheme in ('https','http'):current['url']=val
    return sorted(out,key=lambda x:x['start'])
def fred_csv(content,sid):
    rows=[]
    for r in csv.DictReader(io.StringIO(content.lstrip('\ufeff'))):
        date=r.get('observation_date') or r.get('DATE') or r.get('date')
        try:
            dt.date.fromisoformat(date);v=float(r[sid])
            if math.isfinite(v):rows.append({'day':date,'value':v})
        except (ValueError,TypeError,KeyError):continue
    return sorted(rows,key=lambda x:x['day'])
def rotation(themes,bars,period=20):
    """Use common observation date and exact period endpoint per ticker; no stale mixing."""
    if not 1<=period<=252:raise ValueError('invalid period')
    dates=sorted({v['day'] for rows in bars.values() for v in rows})
    if len(dates)<=period:return []
    end,start=dates[-1],dates[-period-1];returns={}
    for s,rows in bars.items():
        m={r['day']:r for r in rows}
        if start in m and end in m and m[start]['close']>0:
            returns[s]=(m[end]['close']/m[start]['close']-1)*100
    bench=returns.get('SPY');out=[]
    for label,syms in themes.items():
        ids=sorted(set(syms.split()));v=[returns[s] for s in ids if s in returns]
        avg=statistics.mean(v) if v else None
        out.append({'theme':label,'coverage':len(v),'members':len(ids),'return':avg,'positive':sum(x>0 for x in v)/len(v)*100 if v else None,'relative':avg-bench if avg is not None and bench is not None else None,'start':start,'end':end})
    return sorted(out,key=lambda r:r['return'] if r['return'] is not None else -float('inf'),reverse=True)
def headline_study(news,bars):
    """Dated headline association, NOT causal effect: next observed session open→close.
    Exclude same symbol/publication UTC day duplicates. No after-hours timing inference."""
    observations=[];seen=set()
    for n in news:
        stamp=n.get('ts')
        if not stamp:continue
        day=stamp[:10]
        try: dt.date.fromisoformat(day)
        except ValueError:continue
        for symbol in n.get('symbols',[]):
            key=(symbol,day)
            if key in seen:continue
            series=bars.get(symbol,[])
            row=next((b for b in series if b['day']>day),None)
            if not row or row['open']<=0:continue
            # Avoid stale sparse series substituting a distant trading day.
            if (dt.date.fromisoformat(row['day'])-dt.date.fromisoformat(day)).days>7:continue
            seen.add(key);observations.append({'symbol':symbol,'publication_day_utc':day,'next_observed_day':row['day'],'return':(row['close']/row['open']-1)*100,'category':n.get('category',''),'source':n.get('source',''),'title':n.get('title','')})
    vals=[x['return'] for x in observations];return {'count':len(vals),'mean':statistics.mean(vals) if vals else None,'median':statistics.median(vals) if vals else None,'positive':sum(x>0 for x in vals)/len(vals)*100 if vals else None,'rows':observations[:300]}

def classify_trade(stamp,calendar):
    """Classify only if NY timezone and provider calendar are available."""
    try:
        from zoneinfo import ZoneInfo
        t=dt.datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if t.tzinfo is None:return 'unknown'
        ny=t.astimezone(ZoneInfo('America/New_York'))
        date=ny.date().isoformat()
        day=next((r for r in calendar if r.get('date')==date),None)
        if not day:return 'unknown'
        clock=ny.time().replace(tzinfo=None)
        o=dt.time.fromisoformat(day['open']);c=dt.time.fromisoformat(day['close'])
        if o<=clock<c:return 'regular'
        if dt.time(4)<=clock<o:return 'pre'
        if c<=clock<dt.time(20):return 'after'
        return 'other'
    except (ValueError,TypeError,AttributeError,KeyError):return 'unknown'
