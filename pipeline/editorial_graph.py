"""Build an editorial graph from reviewed decisions; never infer identity from topic."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'pilot-output'
def build(articles,decisions):
    ids={x['id'] for x in articles}; used=set(); events=[]; topics={}
    for e in decisions:
        eid=e['event_id']; members=set(e['article_ids'])
        if not members or not members<=ids or members&used:raise ValueError('invalid or overlapping article membership')
        if any(x['event_id']==eid for x in events):raise ValueError('duplicate event ID')
        if not e.get('reviewed_by') or not e.get('rationale'):raise ValueError('review required')
        used|=members;events.append(e)
        for t in e.get('topic_ids',[]):topics.setdefault(t,[]).append(eid)
    return {'articles':articles,'events':events,'topics':[{'topic_id':t,'event_ids':v} for t,v in sorted(topics.items())],'unassigned_article_ids':sorted(ids-used)}
def main():
    rows=json.loads((OUT/'recent.json').read_text())
    graph=build(rows,[])
    (OUT/'editorial-graph.json').write_text(json.dumps(graph,ensure_ascii=False,indent=2))
    print('GRAPH_REPORT',json.dumps({'articles':len(rows),'reviewed_events':0,'unassigned':len(rows)}))
if __name__=='__main__':main()
