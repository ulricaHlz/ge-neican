import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / 'pipeline/run_checks.py'


class CheckScopeTests(unittest.TestCase):
    def run_scope(self, scope, news='assert True', ai='assert False'):
        with tempfile.TemporaryDirectory() as tmp:
            tests = Path(tmp)
            for name, statement in [('news', news), ('ai', ai)]:
                (tests / ('test_' + name + '_probe.py')).write_text(
                    'import unittest\nclass Probe(unittest.TestCase):\n'
                    '    def test_probe(self):\n        ' + statement + '\n', encoding='utf-8')
            return subprocess.run([sys.executable, '-B', str(RUNNER), scope,
                                   '--tests', str(tests)], cwd=ROOT,
                                  capture_output=True, text=True)

    def test_ai_failure_does_not_block_news_but_fails_ai_and_all(self):
        self.assertEqual(self.run_scope('news').returncode, 0)
        self.assertNotEqual(self.run_scope('ai').returncode, 0)
        self.assertNotEqual(self.run_scope('all').returncode, 0)

    def test_news_failure_still_blocks_news(self):
        self.assertNotEqual(self.run_scope('news', news='assert False', ai='assert True').returncode, 0)

    def test_ai_import_failure_is_not_imported_by_news(self):
        with tempfile.TemporaryDirectory() as tmp:
            tests = Path(tmp)
            (tests / 'test_news_probe.py').write_text('import unittest\nclass Probe(unittest.TestCase):\n def test_ok(self): pass\n')
            (tests / 'test_ai_probe.py').write_text("raise RuntimeError('broken AI module')\n")
            result = subprocess.run([sys.executable, '-B', str(RUNNER), 'news', '--tests', str(tests)],
                                    cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('broken AI module', result.stderr)

    def test_empty_suite_cannot_report_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, '-B', str(RUNNER), 'news', '--tests', tmp],
                                    cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)

    def test_publish_retry_uses_news_scope_before_materializing(self):
        from pipeline.publish_retry import materialize_reviewed
        with tempfile.TemporaryDirectory() as tmp, patch('pipeline.publish_retry.subprocess.run') as run:
            run.return_value.stdout = 'head'
            materialize_reviewed(Path(tmp))
            self.assertEqual(run.call_args_list[0].args[0],
                             [sys.executable, '-B', 'pipeline/run_checks.py', 'news'])

    def test_news_workflows_do_not_depend_on_ai_checks(self):
        for name in ('static.yml', 'publish-reviewed.yml', 'collector-pilot.yml'):
            workflow = (ROOT / '.github/workflows' / name).read_text(encoding='utf-8')
            self.assertIn('pipeline/run_checks.py news', workflow, name)
            self.assertNotIn('unittest discover -s tests', workflow, name)
        ai = (ROOT / '.github/workflows/ai-feed-check.yml').read_text(encoding='utf-8')
        self.assertIn('pipeline/run_checks.py ai', ai)
        self.assertIn('pipeline/ai_feed.py --check', ai)
        self.assertNotIn('continue-on-error', ai)
        self.assertNotIn('schedule:', ai)


if __name__ == '__main__':
    unittest.main()
