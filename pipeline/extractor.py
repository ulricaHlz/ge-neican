"""Extract article text from a small stratified sample; no publication."""
import json, concurrent.futures, urllib.request
from pathlib import Path
from collections import Counter,defaultdict
from urllib.parse import urlsplit
import trafilatura
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'pilot-output'
def extract(item):
    result={'id':item['id'],'url':item['url'],'region':item['region'],'source_id':item['source_id']}
    try:
        req=urllib.request.Request(item['url'],headers={'User-Agent':'GlobalAffairsPilot/0.1'})
        with urllib.request.urlopen(req,timeout=15) as resp:
            if 'html' not in resp.headers.get('Content-Type','').lower(): raise ValueError('non HTML')
            html=resp.read(2000000)
        body=trafilatura.extract(html,include_comments=False,include_tables=False) or ''
        result.update(status='ok' if len(body)>=300 else 'short',characters=len(body))
    except Exception as e: result.update(status='error',error=str(e))
    return result
def main():
    items=json.loads((OUT/'recent.json').read_text())
    groups=defaultdict(list)
    for item in items: groups[item['region']].append(item)
    sample=[]
    for region,rows in sorted(groups.items()):
        chosen=[];seen=set()
        for x in rows:
            if x['source_id'] not in seen: chosen.append(x);seen.add(x['source_id'])
        chosen.extend(x for x in rows if x not in chosen)
        sample.extend(chosen[:4])
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(extract,sample))
    report={'sample':len(sample),'status':dict(Counter(x['status'] for x in results)),'by_region':{r:dict(Counter(x['status'] for x in results if x['region']==r)) for r in groups}}
    (OUT/'extraction-report.json').write_text(json.dumps({'report':report,'results':results},ensure_ascii=False,indent=2))
    print('EXTRACTION_REPORT',json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
