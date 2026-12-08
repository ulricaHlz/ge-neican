"""Reconcile editorial work from real decisions/receipts; never approve facts."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

REGIONS=('亚洲','欧洲','美洲','非洲','大洋洲')
SG=timezone(timedelta(hours=8))


def aware(value):
    at=datetime.fromisoformat(value.replace('Z','+00:00'))
    if at.tzinfo is None:raise ValueError('Editorial status requires timezone-aware timestamps')
    return at


def versions(row):
    return {v.get('version') if isinstance(v,dict) else v for v in row.get('lead_versions',[])}


def build_status(decisions,public,receipts,links,now,limit=12,retry_hours=4):
    instant=aware(now);aliases=links.get('aliases',{})
    def canonical(key):
        seen=set()
        while key in aliases:
            if key in seen:raise ValueError('Review alias cycle')
            seen.add(key);key=aliases[key]
        return key
    published={canonical(r['event_id']) for r in public}
    groups={}
    for row in decisions:
        if aware(row['reviewed_at'])>instant:continue
        groups.setdefault(canonical(row['lead_id']),[]).append(row)
    open_rows=[];closed=[]
    for identity,rows in groups.items():
        held=[r for r in rows if r['decision']=='held']
        if not held:continue
        hold=max(held,key=lambda r:aware(r['reviewed_at']))
        at=aware(hold['reviewed_at']);resolved=None
        later_rejections=[r for r in rows if r['decision']=='rejected' and aware(r['reviewed_at'])>=at]
        if later_rejections:
            resolved=dict(status='excluded',reason=max(later_rejections,key=lambda r:aware(r['reviewed_at'])).get('reason','Explicit editorial exclusion'))
        for link in links.get('resolutions',[]):
            if (identity in {canonical(k) for k in link['lead_ids']} and link.get('reason')
                    and at<=aware(link['resolved_at'])<=instant and link['event_id'] in published):
                resolved=dict(status='published',event_id=link['event_id'],reason=link['reason'])
        hold_versions=versions(hold)
        for receipt in receipts:
            if canonical(receipt['event_id']) not in published:continue
            reviewed=aware(receipt['reviewed_at']);stored=aware(receipt['stored_at'])
            keys={canonical(k) for k in receipt.get('candidate_ids',[])}|{canonical(receipt['event_id'])}
            receipt_versions=versions(receipt)
            matches=(hold_versions<=receipt_versions if hold_versions else identity in keys)
            if matches and at<=reviewed<=stored<=instant:
                resolved=dict(status='published',event_id=canonical(receipt['event_id']),reason='Matching approved input actually stored; public record exists.')
        if resolved:
            closed.append(dict(lead_id=identity,title=hold['title'],**resolved));continue
        due=aware(hold['retry_at']) if hold.get('retry_at') else at+timedelta(hours=retry_hours)
        open_rows.append(dict(lead_id=identity,title=hold['title'],reason=hold.get('reason',''),
                              last_reviewed_at=hold['reviewed_at'],retry_at=due.isoformat(timespec='seconds'),
                              due=due<=instant,sources=hold.get('sources',[]),lead_versions=hold.get('lead_versions',[]),
                              candidate_ids=hold.get('candidate_ids',[]),audit_file=hold.get('audit_file'),
                              notice='Unverified editorial work. A published parent event does not prove this follow-up claim.'))
    open_rows.sort(key=lambda r:(not r['due'],aware(r['retry_at']),r['lead_id']))
    due=[r for r in open_rows if r['due']]
    return dict(schema_version=1,generated_at=now,counts=dict(open=len(open_rows),due=len(due),closed=len(closed)),
                due_items=due[:limit],remaining_due=max(0,len(due)-limit),open_items=open_rows,closed_items=closed,
                model_calls=0,notice='Work status only. No source read, factual approval or deployment verification is implied.')


def daily_coverage(public,now,minimum=5,target=10):
    instant=aware(now);today=instant.astimezone(SG).date()
    grouped={r:{} for r in REGIONS}
    for event in public:
        region=event.get('region');identity=event.get('event_id')
        if region in grouped and identity:grouped[region][identity]=event
    result={};unknown=0;unknown_updates=0
    def stamp(value):
        try:return aware(value)
        except (ValueError,TypeError,AttributeError):return None
    for region,events in grouped.items():
        counts=dict(new_publications=0,recent_new_events=0,older_backfills=0,earlier_event_dates=0,
                    updated_events=0,history_enriched_events=0)
        for event in events.values():
            first=stamp(event.get('published_at'))
            if first:
                if first<=instant and first.astimezone(SG).date()==today:
                    counts['new_publications']+=1
                    event_day=datetime.fromisoformat(event['time']).date()
                    age=(today-event_day).days
                    if 0<=age<=3:counts['recent_new_events']+=1
                    else:counts['older_backfills']+=1
                    if event_day<today:counts['earlier_event_dates']+=1
            else:unknown+=1
            kinds=set()
            for update in event.get('updates',[]):
                at=stamp(update.get('at'))
                if at is None:unknown_updates+=1;continue
                if at<=instant and at.astimezone(SG).date()==today:kinds.add(update['kind'])
            counts['updated_events']+=bool(kinds & {'substantive_update','claim_revision'})
            counts['history_enriched_events']+='history_enrichment' in kinds
        counts.update(minimum_goal=minimum,target_goal=target,
                      minimum_gap=max(0,minimum-counts['recent_new_events']),target_gap=max(0,target-counts['recent_new_events']))
        result[region]=counts
    return dict(date=today.isoformat(),timezone='Asia/Singapore',regions=result,unknown_first_publication_count=unknown,unknown_update_time_count=unknown_updates,
                goal_basis='First published today, event date within today and prior three calendar days; older backfills and updates listed separately.',
                quality_first=True,hard_quota=False)


def repository_status(root,now,limit=12):
    data=root/'data';decisions=[];receipts=[]
    read=lambda p:json.loads(p.read_text(encoding='utf-8'))
    for path in sorted((data/'editorial-runs').glob('*.json')):
        run=read(path)
        for decision in run['decisions']:
            row=dict(decision,reviewed_at=run['reviewed_at'],audit_file='data/editorial-runs/'+path.name)
            if decision.get('approval_file'):
                item=read(data/'reviewed'/decision['approval_file'])['items'][0]
                row.update(candidate_ids=item.get('candidate_ids',[]),lead_versions=item.get('lead_versions',[]))
            decisions.append(row)
    for path in sorted((data/'publication').glob('*.json')):
        receipt=read(path)
        bundle_path=data/'reviewed'/receipt['input_file']
        approved={r['event_id']:r for r in read(bundle_path)['items']} if bundle_path.exists() else {}
        for event in receipt['events']:
            item=approved.get(event['event_id'],{})
            receipts.append(dict(event,stored_at=receipt['stored_at'],lead_versions=item.get('lead_versions',[]),
                                 candidate_ids=item.get('candidate_ids',event.get('candidate_ids',[]))))
    public=[item for day in read(data/'index.json') for item in read(data/(day+'.json'))['items']]
    link_path=root/'registry/editorial-links.json'
    links=read(link_path) if link_path.exists() else {}
    event_alias_path=data/'event-aliases.json'
    if event_alias_path.exists():
        links['aliases']={**read(event_alias_path),**links.get('aliases',{})}
    preferences=read(root/'registry/editorial_preferences.json').get('daily_coverage',{})
    status=build_status(decisions,public,receipts,links,now,limit,links.get('retry_hours',4))
    status['daily_coverage']=daily_coverage(public,now,preferences.get('minimum_per_region',5),preferences.get('target_per_region',10))
    return status


def write_status(root,output,now,limit=12):
    status=repository_status(root,now,limit)
    summary={k:v for k,v in status.items() if k not in ('open_items','closed_items')}
    for name,value in [('editorial-status.json',status),('editorial-status-summary.json',summary)]:
        (output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return status
