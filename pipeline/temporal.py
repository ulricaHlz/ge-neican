"""Build transparent temporal indexes from existing events, not invented analysis."""
import json,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];DATA=ROOT/'data'
def build(days,end):
    start=end-datetime.timedelta(days=days-1)
    dates=[d for d in json.loads((DATA/'index.json').read_text()) if str(start)<=d<=str(end)]
    events={}
    for d in sorted(dates):
        for n in json.loads((DATA/(d+'.json')).read_text())['items']:
            events[n.get('event_id',n['title'])]=n
    groups={}
    for k,n in events.items():
        topic=n.get('topic_id') or k
        g=groups.setdefault(topic,{'topic_id':topic,'title':n.get('topic_title',n['title']),'events':[]})
        g['events'].append(n)
    for g in groups.values():g['events'].sort(key=lambda n:n['time'])
    return {'days':days,'from':str(start),'to':str(end),'covered_dates':dates,'mode':'archive_index','groups':list(groups.values()),'analysis_status':'pending_editorial_review'}
def main():
    end=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date()
    out=DATA/'periods';out.mkdir(exist_ok=True)
    for days in (7,30,365):
        (out/(str(days)+'.json')).write_text(json.dumps(build(days,end),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
