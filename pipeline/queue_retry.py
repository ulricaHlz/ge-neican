"""Rebuild derived queue after concurrent publication, retaining newest discovery."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
try:
    from .publish_retry import publish_with_retry
except ImportError:
    from publish_retry import publish_with_retry


def import_snapshots(repo, source):
    if source is None:
        return
    found = 0
    for lane in ('urgent', 'routine'):
        folder = source / ('news-monitor-' + lane)
        paths = [folder/'health.json', folder/'candidates.json']
        if not all(p.is_file() for p in paths):
            continue
        incoming = json.loads(paths[0].read_text(encoding='utf-8'))
        stamp = datetime.fromisoformat(incoming['checked_at'].replace('Z','+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Discovery timestamp requires a timezone')
        target_health = repo/'data/discovery-health'/(lane+'.json')
        if target_health.exists():
            previous = json.loads(target_health.read_text(encoding='utf-8'))
            old = datetime.fromisoformat(previous['checked_at'].replace('Z','+00:00'))
            if old >= stamp:
                found += 1
                continue
        # Copy each actual lane pair; never replace newer evidence with a retry.
        for src, target in ((paths[0],target_health),(paths[1],repo/'data/discovery'/(lane+'.json'))):
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,target)
        found += 1
    if not found:
        raise ValueError('No complete discovery artifact pair available')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--retry-root',type=Path,required=True)
    parser.add_argument('--discovery-input',type=Path)
    args=parser.parse_args()
    snapshots=args.discovery_input.resolve() if args.discovery_input else None
    def materialize(repo):
        import_snapshots(repo,snapshots)
        for script in ('source_health.py','lead_queue.py'):
            subprocess.run([sys.executable,'-B','pipeline/'+script],cwd=repo,check=True)
    revision=publish_with_retry(Path.cwd(),args.retry_root,materialize=materialize,
                                commit_message='Refresh unified unverified lead queue')
    print('Queue evidence committed: '+revision)


if __name__=='__main__':main()
