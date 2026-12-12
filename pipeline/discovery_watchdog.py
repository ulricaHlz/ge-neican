"""Recover overdue source discovery; never read, approve or publish news."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from urllib.request import Request, urlopen

WORKFLOW = 'news-monitor.yml'
ACTIVE = {'queued', 'in_progress', 'waiting', 'pending', 'requested'}


def stamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Run timestamp has no timezone')
    return parsed


def decide(runs, complete_ids, now, stale_hours=6, cooldown_minutes=60):
    runs = [r for r in runs if r.get('head_branch') == 'main']
    if any(r.get('status') in ACTIVE for r in runs):
        return {'action': 'skip', 'reason': 'discovery_active'}
    successes = [r for r in runs if r.get('conclusion') == 'success' and r['id'] in complete_ids]
    last = max((stamp(r['created_at']) for r in successes), default=None)
    if last and now - last <= timedelta(hours=stale_hours):
        return {'action': 'skip', 'reason': 'both_lanes_recent', 'last_success_at': last.isoformat()}
    recent = max((stamp(r['created_at']) for r in runs), default=None)
    if recent and now - recent < timedelta(minutes=cooldown_minutes):
        return {'action': 'skip', 'reason': 'retry_cooldown', 'last_attempt_at': recent.isoformat()}
    return {'action': 'dispatch', 'reason': 'both_lanes_overdue',
            'last_success_at': last.isoformat() if last else None}


def api(repo, path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request('https://api.github.com/repos/' + repo + '/' + path, data=body,
                      headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                               'Accept': 'application/vnd.github+json',
                               'X-GitHub-Api-Version': '2022-11-28',
                               'User-Agent': 'ge-neican-discovery-watchdog'},
                      method='POST' if payload is not None else 'GET')
    with urlopen(request, timeout=30) as response:
        data = response.read()
    return json.loads(data) if data else None


def check(repo, now):
    runs = api(repo, 'actions/workflows/' + WORKFLOW + '/runs?branch=main&per_page=100')['workflow_runs']
    complete = set()
    for run in [r for r in runs if r.get('conclusion') == 'success'][:5]:
        artifacts = api(repo, 'actions/runs/' + str(run['id']) + '/artifacts?per_page=100')['artifacts']
        names = {a['name'] for a in artifacts if not a.get('expired')}
        if {'news-monitor-urgent', 'news-monitor-routine'} <= names:
            complete.add(run['id'])
    return decide(runs, complete, now)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dispatch', action='store_true')
    args = parser.parse_args()
    repo = os.environ['GITHUB_REPOSITORY']
    result = check(repo, datetime.now(timezone.utc))
    # Re-read just before mutation: another check may have started discovery.
    if args.dispatch and result['action'] == 'dispatch':
        result = check(repo, datetime.now(timezone.utc))
        if result['action'] == 'dispatch':
            api(repo, 'actions/workflows/' + WORKFLOW + '/dispatches',
                {'ref': 'main', 'inputs': {'lane': 'all'}})
            result['action'] = 'dispatched'
    print(json.dumps(result))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as handle:
            handle.write('\nDiscovery freshness guard: `' + json.dumps(result) + '`\n')


if __name__ == '__main__':
    main()
