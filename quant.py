"""Deterministic research calculations. No market data or recommendations are generated here."""
import math, statistics
def finite(v):
    return isinstance(v,(int,float)) and math.isfinite(v)
def ret(a,b):
    return (b/a-1)*100 if finite(a) and finite(b) and a>0 else None
def series_metrics(bars):
    b=sorted((x for x in bars if finite(x.get('close')) and x['close']>0),key=lambda x:x['day'])
    if not b:return {}
    c=[x['close'] for x in b];out={'as_of':b[-1]['day'],'observations':len(b)}
    for n in (1,5,10,20,60,120,252):out['r'+str(n)]=ret(c[-n-1],c[-1]) if len(c)>n else None
    for n in (20,50,200):out['ma'+str(n)]=statistics.mean(c[-n:]) if len(c)>=n else None
    last=c[-1]
    for n in (20,52*5):
        out['high'+str(n)]=max(x['high'] for x in b[-n:]) if len(b)>=n else None
    if len(c)>=15:
        # Wilder RSI: seed 14 simple gains/losses, then smoothing.
        changes=[y-x for x,y in zip(c,c[1:])]
        g=sum(max(x,0) for x in changes[:14])/14;l=sum(max(-x,0) for x in changes[:14])/14
        for x in changes[14:]:g=(g*13+max(x,0))/14;l=(l*13+max(-x,0))/14
        out['rsi14']=100-100/(1+g/l) if l else (100 if g else 50)
    else:out['rsi14']=None
    if len(c)>=21:
        rr=[math.log(y/x) for x,y in zip(c[-21:-1],c[-20:])]
        out['vol20']=statistics.stdev(rr)*math.sqrt(252)*100
    else:out['vol20']=None
    if len(b)>=15:
        trs=[max(x['high']-x['low'],abs(x['high']-prev['close']),abs(x['low']-prev['close'])) for prev,x in zip(b,b[1:])]
        atr=sum(trs[:14])/14
        for tr in trs[14:]:atr=(atr*13+tr)/14
        out['atr14']=atr
    else:out['atr14']=None
    out['dist_ma20']=ret(out['ma20'],last)
    return out
def donchian(bars,lookback=20,hold=5,fee_bps=10,start=None,end=None):
    """Prior N highs; signal at close, enter next open, exit close on Nth holding session.
    Each ticker has at most one position. Cost in bps per side. No partial-period trades."""
    if not 2<=lookback<=252 or not 1<=hold<=60 or not 0<=fee_bps<=500:raise ValueError('bad parameters')
    results=[]
    for sym,rows in bars.items():
        bs=sorted(rows,key=lambda r:r['day']);next_allowed=lookback
        for i in range(lookback,len(bs)-hold):
            if i<next_allowed:continue
            signal=bs[i];entry=bs[i+1];exit=bs[i+hold]
            if start and signal['day']<start:continue
            if end and exit['day']>end:continue
            if not all(finite(v) and v>0 for v in (entry.get('open'),exit.get('close'),signal.get('close'))):continue
            if not signal['close']>max(r['high'] for r in bs[i-lookback:i]):continue
            gross=ret(entry['open'],exit['close'])
            fee=fee_bps/10000
            net=(exit['close']*(1-fee)/(entry['open']*(1+fee))-1)*100
            results.append({'symbol':sym,'signal':signal['day'],'entry':entry['day'],'exit':exit['day'],'entry_price':entry['open'],'exit_price':exit['close'],'gross':gross,'net':net})
            next_allowed=i+hold # signal at exit close allows next-day entry, no overlap
    results.sort(key=lambda r:(r['signal'],r['symbol']))
    v=[r['net'] for r in results];n=len(v)
    return {'count':n,'mean':statistics.mean(v) if n else None,'median':statistics.median(v) if n else None,'win_rate':sum(x>0 for x in v)/n*100 if n else None,'best':max(v) if n else None,'worst':min(v) if n else None,'trades':results}
def session_quality(quotes,coverage):
    """Grouping by last observed date and feed, not exchange-calendar determination."""
    valid=[q for q in quotes if isinstance(q.get('ts'),str) and len(q['ts'])>=10]
    latest=max((q['ts'][:10] for q in valid),default=None)
    groups={}
    for q in valid:
        k=(q['source'],q['ts'][:10]);groups[k]=groups.get(k,0)+1
        q['session_current']=q['ts'][:10]==latest
    latest_groups=[(k,v) for k,v in groups.items() if k[1]==latest]
    primary=max(latest_groups,key=lambda kv:(kv[1],kv[0][0]))[0][0] if latest_groups else None
    for q in valid:q['session_selected']=q['session_current'] and q['source']==primary
    return {'primary_source':primary,'primary_count':sum(q['session_selected'] for q in valid),'latest_observed_date':latest,'same_date_count':sum(q['session_current'] for q in valid),'old_date_count':sum(not q['session_current'] for q in valid),'observed_count':len(valid),'configured_count':coverage,'groups':[{'source':k[0],'date':k[1],'count':v} for k,v in sorted(groups.items(),key=lambda kv:(kv[0][1],kv[1]),reverse=True)]}
