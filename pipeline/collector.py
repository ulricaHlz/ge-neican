import json, urllib.request, concurrent.futures, hashlib, datetime, xml.etree.ElementTree as ET
from pathlib import Path
from email.utils import parsedate_to_datetime
from html import unescape
import re

def parse_date(s):
    if not s: return None
    try: d=parsedate_to_datetime(s)
    except Exception:
        try: d=datetime.datetime.fromisoformat(s.replace('Z','+00:00'))
        except Exception: return None
    if d.tzinfo is None: return None
    return d.astimezone(datetime.timezone.utc)

def clean(s):
    return unescape(re.sub(r'<[^>]+>', ' ', s or '')).strip()

ROOT=Path(__file__).resolve().parents[1]
def collect(s):
    if s['method']!='rss': return {'id':s['id'],'status':'manual_pending','items':[]}
    try:
        req=urllib.request.Request(s['url'],headers={'User-Agent':'GlobalAffairsPilot/0.1'})
        with urllib.request.urlopen(req,timeout=15) as response:
            root=ET.fromstring(response.read(3000000))
        items=[]
        for e in root.findall('.//item')+root.findall('.//{*}entry'):
            title=e.findtext('title') or e.findtext('{*}title')
            link=e.findtext('link')
            if not link:
                node=e.find('{*}link')
                link=node.get('href') if node is not None else None
            if title and link and link.startswith(('https://','http://')):
                items.append({'id':hashlib.sha256(link.encode()).hexdigest(),'title':title,'url':link,'source_id':s['id'],'region':s['region'],'published':e.findtext('pubDate') or e.findtext('{*}published') or e.findtext('{*}updated') or e.findtext('{*}date'),'summary':clean(e.findtext('description') or e.findtext('{*}summary') or e.findtext('{*}description'))})
        return {'id':s['id'],'status':'ok' if items else 'empty','items':items[:30]}
    except Exception as e: return {'id':s['id'],'status':'error','error':str(e),'items':[]}
def main():
    sources=json.loads((ROOT/'registry/sources.json').read_text())
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool: results=list(pool.map(collect,sources))
    seen={}
    for r in results:
        for item in r.pop('items'): seen[item['id']]=item
    now=datetime.datetime.now(datetime.timezone.utc)
    recent=[]; undated=[]; older=[]; future=[]
    for item in seen.values():
        d=parse_date(item['published'])
        if d is None: undated.append(item)
        elif d>now+datetime.timedelta(minutes=10): future.append(item)
        elif d>=now-datetime.timedelta(hours=72): recent.append(item)
        else: older.append(item)
    report={'time':now.isoformat(),'health':results,'unique_candidates':len(seen),'recent_72h':len(recent),'recent_24h':sum(parse_date(x['published'])>=now-datetime.timedelta(hours=24) for x in recent),'undated':len(undated),'older':len(older),'future':len(future),'with_summary':sum(bool(x['summary']) for x in recent),'recent_by_region':{r:sum(x['region']==r for x in recent) for r in sorted({s['region'] for s in sources})}}
    out=ROOT/'pilot-output';out.mkdir(exist_ok=True)
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (out/'candidates.json').write_text(json.dumps(list(seen.values()),ensure_ascii=False,indent=2))
    (out/'recent.json').write_text(json.dumps(recent,ensure_ascii=False,indent=2))
    (out/'undated.json').write_text(json.dumps(undated,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__': main()
