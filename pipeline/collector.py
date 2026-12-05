import json, urllib.request, concurrent.futures, hashlib, datetime, xml.etree.ElementTree as ET
from pathlib import Path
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
                items.append({'id':hashlib.sha256(link.encode()).hexdigest(),'title':title,'url':link,'source_id':s['id'],'region':s['region'],'published':e.findtext('pubDate') or e.findtext('{*}published') or e.findtext('{*}updated')})
        return {'id':s['id'],'status':'ok' if items else 'empty','items':items[:30]}
    except Exception as e: return {'id':s['id'],'status':'error','error':str(e),'items':[]}
def main():
    sources=json.loads((ROOT/'registry/sources.json').read_text())
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool: results=list(pool.map(collect,sources))
    seen={}
    for r in results:
        for item in r.pop('items'): seen[item['id']]=item
    report={'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':results,'unique_candidates':len(seen)}
    out=ROOT/'pilot-output';out.mkdir(exist_ok=True)
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (out/'candidates.json').write_text(json.dumps(list(seen.values()),ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__': main()
