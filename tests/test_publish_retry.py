import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from pipeline.publish_retry import publish_with_retry


def git(path,*args):
    return subprocess.run(['git','-C',str(path),*args],check=True,capture_output=True,text=True).stdout.strip()


class PublishRetryTests(unittest.TestCase):
    def test_remote_advance_rebuilds_without_losing_either_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); remote=base/'remote.git'; local=base/'local'; other=base/'other'
            subprocess.run(['git','init','--bare',str(remote)],check=True,capture_output=True)
            subprocess.run(['git','clone',str(remote),str(local)],check=True,capture_output=True)
            for p in [local]:
                git(p,'config','user.name','Test');git(p,'config','user.email','test@example.test')
            git(local,'checkout','-b','main')
            (local/'data').mkdir();(local/'data/news.json').write_text('{}')
            git(local,'add','data');git(local,'commit','-m','initial');git(local,'push','origin','main')
            subprocess.run(['git','clone','-b','main',str(remote),str(other)],check=True,capture_output=True)
            git(other,'config','user.name','Other');git(other,'config','user.email','other@example.test')
            calls=[]
            def materialize(checkout):
                calls.append(checkout)
                path=checkout/'data/news.json'; data=json.loads(path.read_text());data['approved']='news';path.write_text(json.dumps(data))
                if len(calls)==1:
                    (other/'data/news.json').write_text(json.dumps({'concurrent':'keep'}))
                    git(other,'add','data');git(other,'commit','-m','concurrent');git(other,'push','origin','main')
            result=publish_with_retry(local,base/'retry',materialize=materialize)
            git(other,'pull','--ff-only','origin','main')
            self.assertEqual(json.loads((other/'data/news.json').read_text()),{'concurrent':'keep','approved':'news'})
            self.assertEqual(len(calls),2)
            self.assertEqual(result,git(other,'rev-parse','HEAD'))

    def test_materialization_error_is_not_retried_or_published(self):
        def fail(path):raise ValueError('bad approval')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'bad approval'):
                publish_with_retry(Path(tmp),Path(tmp)/'retry',materialize=fail)
