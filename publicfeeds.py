"""Free-read public adapters; no tokens, no writes, no scraping, no full article storage."""
import datetime as dt, html, re, urllib.parse
from html.parser import HTMLParser
UTC=dt.timezone.utc
class Text(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.bits=[]
    def handle_data(self,v):self.bits.append(v)
def plain(v,limit=180):
    p=Text()
    try:p.feed(str(v or ''))
    except (ValueError,TypeError):return ''
    return ' '.join(' '.join(p.bits).split())[:limit]
def valid_url(v):
    try:
        u=urllib.parse.urlparse(str(v or ''));return u.scheme in ('http','https') and bool(u.hostname)
    except ValueError:return False
def bluesky(payload):
    for p in payload.get('posts',[]):
        r=p.get('record') or {};uri=p.get('uri','')
        m=re.fullmatch(r'at://(did:[^/]+)/app\.bsky\.feed\.post/([A-Za-z0-9._~-]+)',uri)
        if not m:continue
        title=plain(r.get('text'))
        if title:yield {'source':'Bluesky','category':'커뮤니티','title':title,'url':'https://bsky.app/profile/'+urllib.parse.quote(m[1],safe=':')+'/post/'+m[2],'ts':r.get('createdAt'),'time_type':'publication'}
def mastodon(payload):
    if not isinstance(payload,list):raise ValueError('not status list')
    for p in payload:
        # Do not collect non-public posts, even if endpoint behavior changes.
        if p.get('visibility')!='public' or p.get('reblog'):continue
        url=p.get('url') or p.get('uri');title=plain(p.get('content'))
        if valid_url(url) and title:yield {'source':'Mastodon','category':'커뮤니티','title':title,'url':url,'ts':p.get('created_at'),'time_type':'publication'}
def hackernews(payload):
    for p in payload.get('hits',[]):
        pid=str(p.get('objectID',''));title=plain(p.get('title') or p.get('story_title'),250)
        if re.fullmatch(r'\d+',pid) and title:
            yield {'source':'Hacker News','category':'커뮤니티','title':title,'url':'https://news.ycombinator.com/item?id='+pid,'ts':p.get('created_at'),'time_type':'publication'}
def gdelt(payload):
    for p in payload.get('articles',[]):
        url=p.get('url');title=plain(p.get('title'),250);seen=p.get('seendate','')
        try:stamp=dt.datetime.strptime(seen,'%Y%m%dT%H%M%SZ').replace(tzinfo=UTC).isoformat()
        except (ValueError,TypeError):stamp=None
        if valid_url(url) and title:
            domain=urllib.parse.urlparse(url).hostname or 'Unknown'
            yield {'source':'GDELT / '+domain,'category':'뉴스','title':title,'url':url,'ts':stamp,'time_type':'detected'}
def tasks(config):
    """Return source name, parser, request URLs and query parameters. Limited queries per cycle."""
    enabled=config.get('public_sources',{})
    if enabled.get('bluesky',True):
        yield 'Bluesky',bluesky,[('https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts',{'q':q,'sort':'latest','limit':30}) for q in config.get('bluesky_queries',['stock market','semiconductor','earnings','Federal Reserve'])[:6]]
    if enabled.get('mastodon',True):
        yield 'Mastodon',mastodon,[('https://mastodon.social/api/v1/timelines/tag/'+urllib.parse.quote(tag,safe=''),{'limit':30}) for tag in config.get('mastodon_tags',['stocks','finance','semiconductors','investing'])[:6] if re.fullmatch(r'[A-Za-z0-9_]{1,40}',tag)]
    if enabled.get('hackernews',True):
        since=int((dt.datetime.now(UTC)-dt.timedelta(days=2)).timestamp())
        yield 'Hacker News',hackernews,[('https://hn.algolia.com/api/v1/search_by_date',{'query':q,'tags':'story','hitsPerPage':30,'numericFilters':'created_at_i>'+str(since)}) for q in config.get('hackernews_queries',['semiconductor','AI infrastructure','stock market','earnings'])[:6]]
    if enabled.get('gdelt',True):
        yield 'GDELT',gdelt,[('https://api.gdeltproject.org/api/v2/doc/doc',{'query':q,'mode':'artlist','format':'json','timespan':'24h','sort':'DateDesc','maxrecords':75}) for q in config.get('gdelt_queries',['("stock market" OR earnings OR semiconductor) sourcelang:english'])[:3]]
