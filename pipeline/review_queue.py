"""Prepare review queue, never publish. Ranking is a heuristic, not verified importance."""
import json,re
from pathlib import Path
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'pilot-output'
TERMS={'军事':r'\b(war|military|defen[cs]e|missile|ceasefire|troops|navy|attack|nato)\b|軍|军|防衛|戦争|guerra|militar','政治':r'\b(election|government|president|minister|parliament|treaty|sanctions|diplomacy|summit)\b|選挙|选举|政府|外交|eleição|governo','经济':r'\b(trade|economy|inflation|investment|tariff|bank|gdp|oil|semiconductor)\b|経済|经济|投资|comércio|economia'}
def main():
    groups=json.loads((OUT/'groups.json').read_text())
    registry={s['id']:s for s in json.loads((ROOT/'registry/sources.json').read_text())}
    queue=[]
    for g in groups:
        rows=g['items']; t=' '.join(x['title']+' '+x.get('summary','') for x in rows).lower()
        hits={k:len(re.findall(p,t,re.I)) for k,p in TERMS.items()}
        topic=max(hits,key=hits.get) if max(hits.values()) else '待分类'
        score=min(20,5*max(hits.values()))+min(10,5*(len(g['source_ids'])-1))+5*any(registry[x['source_id']]['type']=='government' for x in rows)
        queue.append({'candidate_id':g['candidate_id'],'channel_region':rows[0]['region'],'topic_hint':topic,'triage_score':score,'importance_score':None,'verification':'pending','event_region':None,'items':rows})
    queue.sort(key=lambda x:-x['triage_score'])
    buckets=defaultdict(list)
    for x in queue:buckets[x['channel_region']].append(x)
    sample=[x for rows in buckets.values() for x in rows[:12]]
    report={'candidates':len(queue),'review_sample':len(sample),'topic_hints':dict(Counter(x['topic_hint'] for x in queue)),'sample_by_channel':dict(Counter(x['channel_region'] for x in sample))}
    (OUT/'review-queue.json').write_text(json.dumps(queue,ensure_ascii=False,indent=2))
    (OUT/'review-sample.json').write_text(json.dumps(sample,ensure_ascii=False,indent=2))
    print('REVIEW_REPORT',json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
