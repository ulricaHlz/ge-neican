"""Validate explicitly reviewed events; dry-run by default. Never publish candidates."""
import json, argparse, datetime, os, tempfile
from pathlib import Path
from urllib.parse import urlsplit
try:
    from .editorial_scoring import classify_scores
    from .auto_editor import attributed_report_errors
except ImportError:
    from editorial_scoring import classify_scores
    from auto_editor import attributed_report_errors
ROOT=Path(__file__).resolve().parents[1]
REGIONS={'亚洲','欧洲','美洲','非洲','大洋洲'}
def validate(n):
    errors=[]
    for k in ('event_id','title','time','facts','category','region'):
        if not n.get(k): errors.append('missing '+k)
    if n.get('region') not in REGIONS: errors.append('invalid region')
    if n.get('category') not in ('政治','军事','经济'): errors.append('invalid category')
    try: datetime.date.fromisoformat(n['time'])
    except Exception: errors.append('invalid date')
    if n.get('verification') not in ('A','B','C'): errors.append('unverified')
    if n.get('verification')=='C' and not n.get('uncertainty'): errors.append('attribution required')
    immediate=n.get('immediate_score');longitudinal=n.get('longitudinal_score')
    if immediate is not None or longitudinal is not None:
        try:
            expected_level=classify_scores(immediate,longitudinal)
            if n.get('display_level')!=expected_level:errors.append('display level does not match scores')
        except ValueError:errors.append('importance')
    else:
        score=n.get('importance_score')
        if not isinstance(score,(int,float)) or not 60<=score<=100: errors.append('importance')
    sources=n.get('sources',[])
    if not sources or any(urlsplit(s.get('url','')).scheme!='https' or urlsplit(s.get('url','')).path in ('','/') for s in sources): errors.append('specific source required')
    if n.get('verification') in ('A','B') and len({urlsplit(s.get('url','')).hostname for s in sources})<2:
        if attributed_report_errors(n):errors.append('independent evidence review or eligible attributed report required')
    if not n.get('reviewed_by') or not n.get('evidence_notes'): errors.append('review record required')
    return errors
def write(path,data):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd,'w') as f: json.dump(data,f,ensure_ascii=False,indent=2)
    os.replace(tmp,path)
def main():
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('--apply',action='store_true');args=p.parse_args()
    rows=json.loads(Path(args.input).read_text())['items']
    failures=[{'id':n.get('event_id'),'errors':e} for n in rows if (e:=validate(n))]
    print(json.dumps({'reviewed':len(rows),'rejected':failures,'apply':args.apply},ensure_ascii=False))
    if failures: raise SystemExit(1)
    if not args.apply:return
    data=ROOT/'data';idx=data/'index.json';dates=set(json.loads(idx.read_text()))
    for d in sorted({n['time'] for n in rows}):
        path=data/(d+'.json');old=json.loads(path.read_text()) if path.exists() else {'items':[]}
        merged={n['event_id']:n for n in old['items']}
        for n in rows:
            if n['time']==d:merged[n['event_id']]={k:v for k,v in n.items() if k not in ('reviewed_by','evidence_notes')}
        old['items']=list(merged.values());write(path,old);dates.add(d)
    write(idx,sorted(dates,reverse=True))
if __name__=='__main__':main()
