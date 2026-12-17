"""Read-only recovery eligibility. Never approves news or changes a schedule."""
import argparse
import base64
from datetime import datetime, timezone
import json
import subprocess


def aware(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('Timezone required')
    return stamp


def decide(*, now, reviewed_at, inbox_at, original_state, publication_active, recovery_mode=False):
    try:
        current, reviewed, inbox = map(aware, (now, reviewed_at, inbox_at))
        if reviewed > current or inbox > current:
            raise ValueError('Future evidence')
    except (ValueError, AttributeError, TypeError):
        return dict(action='blocked', reason='missing_or_invalid_evidence')
    if original_state not in {'active', 'idle', 'unavailable'}:
        return dict(action='blocked', reason='unknown_original_state')
    if original_state == 'active' or publication_active:
        return dict(action='skip', reason='editor_or_publisher_active')
    threshold = 2 if recovery_mode and original_state == 'unavailable' else 8
    if (current - reviewed).total_seconds() < threshold * 3600:
        return dict(action='skip', reason='editor_current')
    if (current - inbox).total_seconds() < 2 * 3600:
        return dict(action='skip', reason='recent_handoff_wait_for_processing')
    return dict(action='recover', reason=('continue_existing_recovery' if threshold == 2
                else 'editor_stale_no_active_publication'),
                max_items=6, notice='Eligibility only. Read actual sources, retain private holds, '
                'use existing editorial-inbox and recheck the evidence before committing.')


def api(repo, path):
    result = subprocess.run(['gh', 'api', 'repos/' + repo + '/' + path],
                            capture_output=True, text=True, encoding='utf-8', timeout=45)
    if result.returncode:
        raise RuntimeError('GitHub evidence read failed')
    return json.loads(result.stdout)


def check(repo, original_state):
    head = api(repo, 'git/ref/heads/main')['object']['sha']
    file = api(repo, 'contents/data/workflow-status.json?ref=' + head)
    status = json.loads(base64.b64decode(file['content']))
    audit_path = status.get('latest_editorial', {}).get('audit_file')
    if not audit_path or not audit_path.startswith('data/editorial-runs/') or '..' in audit_path:
        return dict(action='blocked', reason='missing_editorial_audit')
    audit = json.loads(base64.b64decode(api(repo, 'contents/' + audit_path + '?ref=' + head)['content']))
    recovery_mode = audit.get('reviewed_by') in {
        'Codex自动模型编辑（用户授权恢复及积压补核）',
        'Codex自动模型编辑（同轮积压恢复续批）',
        'Codex自动模型编辑（编辑失联恢复）'}
    inbox = api(repo, 'commits?path=data/editorial-inbox&per_page=1')
    if not inbox:
        return dict(action='blocked', reason='missing_inbox_history')
    runs = api(repo, 'actions/workflows/publish-reviewed.yml/runs?per_page=100')['workflow_runs']
    active = any(r['status'] != 'completed' for r in runs)
    result = decide(now=datetime.now(timezone.utc).isoformat(),
                    reviewed_at=status.get('latest_editorial', {}).get('reviewed_at'),
                    inbox_at=inbox[0]['commit']['committer']['date'],
                    original_state=original_state, publication_active=active,
                    recovery_mode=recovery_mode)
    result.update(revision=head, audit=status.get('latest_editorial', {}).get('audit_file'),
                  inbox_commit=inbox[0]['sha'])
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='ulricaHlz/ge-neican')
    parser.add_argument('--original-state', choices=['active', 'idle', 'unavailable'], required=True)
    args = parser.parse_args()
    try:
        outcome = check(args.repo, args.original_state)
    except (RuntimeError, subprocess.TimeoutExpired, ValueError, KeyError):
        outcome = dict(action='blocked', reason='evidence_read_failed')
    print(json.dumps(outcome, ensure_ascii=False))
