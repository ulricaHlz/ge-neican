"""Conservative same-language title grouping; candidates only."""
import json,re,unicodedata
from pathlib import Path
from difflib import SequenceMatcher
from collections import Counter
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'pilot-output'
def norm(s):
    return re.sub(r'[^\w]+',' ',unicodedata.normalize('NFKC',s).casefold()).strip()
def similar(a,b):
    if not a or not b: return False
    if a==b: return True
    if min(len(a),len(b))<35: return False
    aa,bb=set(a.split()),set(b.split())
    return len(aa&bb)/max(1,len(aa|bb))>=0.65 and SequenceMatcher(None,a,b).ratio()>=0.85
def main():
    items=json.loads((OUT/'recent.json').read_text())
    groups=[]
    for item in items:
        title=norm(item['title'])
        group=next((g for g in groups if all(similar(title,norm(x['title'])) for x in g['items'])),None)
        if group is None:
            group={'candidate_id':item['id'],'items':[],'status':'unverified'}
            groups.append(group)
        group['items'].append(item)
    for g in groups:
        g['source_ids']=sorted({x['source_id'] for x in g['items']})
        g['domains']=sorted({urlsplit(x['url']).hostname for x in g['items']})
    report={'input':len(items),'groups':len(groups),'multi_item_groups':sum(len(g['items'])>1 for g in groups),'multi_source_groups':sum(len(g['source_ids'])>1 for g in groups),'group_sizes':dict(Counter(len(g['items']) for g in groups))}
    (OUT/'groups.json').write_text(json.dumps(groups,ensure_ascii=False,indent=2))
    (OUT/'group-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('GROUP_REPORT',json.dumps(report))
if __name__=='__main__':main()
