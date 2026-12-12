"""Rebuild reviewed records on a fresh remote base after a competing push."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def git(repo,*args):
    return subprocess.run(['git','-C',str(repo),*args],check=True,capture_output=True,text=True).stdout.strip()


def materialize_reviewed(repo):
    for args in [('pipeline/run_checks.py','news'),
                 ('pipeline/editorial_intake.py','--apply'),
                 ('pipeline/reviewed_publish.py','--apply'),
                 ('pipeline/event_merge.py','--apply'),
                 ('pipeline/lead_queue.py',),
                 ('pipeline/rolling_periods.py',)]:
        subprocess.run([sys.executable,'-B',*args],cwd=repo,check=True)
    with TemporaryDirectory(prefix='reviewed-stage-check-') as temporary:
        subprocess.run([sys.executable,'-B','pipeline/stage_pages.py',temporary,
                        git(repo,'rev-parse','HEAD')],cwd=repo,check=True)


def publish_with_retry(repo,retry_root,materialize=materialize_reviewed,max_attempts=3,commit_message='Publish explicitly reviewed news records'):
    repo=repo.resolve();retry_root=retry_root.resolve()
    current=repo
    for attempt in range(max_attempts):
        materialize(current)  # Invalid approvals fail immediately, never bypass gates.
        base=git(current,'rev-parse','HEAD')
        git(current,'add','--','data')
        if not git(current,'diff','--cached','--name-only'):
            return base
        git(current,'commit','-m',commit_message)
        revision=git(current,'rev-parse','HEAD')
        try:
            git(current,'push','origin','HEAD:main')
            return revision
        except subprocess.CalledProcessError:
            git(repo,'fetch','origin','main')
            remote=git(repo,'rev-parse','origin/main')
            if remote==base or attempt+1>=max_attempts:
                raise
            # Recompute from latest inputs and receipts instead of merging stale
            # generated queues/archives. Never force-push, reset or discard files.
            retry_root.mkdir(parents=True,exist_ok=True)
            current=retry_root/('attempt-'+str(attempt+2))
            if current.exists():raise ValueError('Retry directory already exists')
            git(repo,'worktree','add','--detach',str(current),remote)
    raise RuntimeError('Publication retry budget exhausted')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--retry-root',type=Path,required=True)
    parser.add_argument('--sha-output',type=Path,required=True)
    args=parser.parse_args()
    revision=publish_with_retry(Path.cwd(),args.retry_root)
    args.sha_output.write_text(revision+'\n',encoding='ascii')
    print('Reviewed records committed: '+revision)
