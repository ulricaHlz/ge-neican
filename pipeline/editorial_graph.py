"""Build an editorial graph from reviewed decisions; never infer identity from topic."""
import json
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'pilot-output'
RELATION_TYPES={'continuation','response','contradiction','correction','policy_reversal','context','temporal_association','supersedes','causes'}
EVIDENCE_LEVELS={'editorial_association','source_supported','claim_level_evidence'}
def build(articles,decisions):
    ids={x['id'] for x in articles}; used=set(); events=[]; topics={}
    event_ids=[e['event_id'] for e in decisions]
    if len(event_ids)!=len(set(event_ids)):raise ValueError('duplicate event ID')
    for e in decisions:
        eid=e['event_id']; members=set(e['article_ids'])
        if not members or not members<=ids or members&used:raise ValueError('invalid or overlapping article membership')
        if not e.get('reviewed_by') or not e.get('rationale'):raise ValueError('review required')
        used|=members;events.append(e)
        for t in e.get('topic_ids',[]):topics.setdefault(t,[]).append(eid)
    relations=[];seen_relations=set();event_id_set=set(event_ids)
    for e in decisions:
        for relation in e.get('event_relations',[]):
            target=relation.get('target_event_id');relation_type=relation.get('type');level=relation.get('evidence_level')
            if target not in event_id_set:raise ValueError('unknown relation target')
            if target==e['event_id']:raise ValueError('self relation is not allowed')
            if relation_type not in RELATION_TYPES:raise ValueError('unsupported relation type')
            if level not in EVIDENCE_LEVELS:raise ValueError('unsupported evidence level')
            if not relation.get('rationale'):raise ValueError('relation rationale required')
            evidence_sources=relation.get('evidence_sources',[])
            if relation_type=='causes':
                valid_sources=isinstance(evidence_sources,list) and bool(evidence_sources) and all(urlsplit(url).scheme=='https' and urlsplit(url).netloc for url in evidence_sources)
                if level!='claim_level_evidence' or not valid_sources:raise ValueError('causal relation requires claim-level evidence')
            key=(e['event_id'],target,relation_type)
            if key in seen_relations:raise ValueError('duplicate event relation')
            seen_relations.add(key)
            edge={'source_event_id':e['event_id'],**relation}
            relations.append(edge)
    return {'articles':articles,'events':events,'topics':[{'topic_id':t,'event_ids':v} for t,v in sorted(topics.items())],'event_relations':relations,'unassigned_article_ids':sorted(ids-used)}
def main():
    rows=json.loads((OUT/'recent.json').read_text())
    graph=build(rows,[])
    (OUT/'editorial-graph.json').write_text(json.dumps(graph,ensure_ascii=False,indent=2))
    print('GRAPH_REPORT',json.dumps({'articles':len(rows),'reviewed_events':0,'unassigned':len(rows)}))
if __name__=='__main__':main()
