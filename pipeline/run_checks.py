"""Run explicit news or AI checks without importing the other product's tests."""
import argparse
from fnmatch import fnmatch
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def suite_for(tests: Path, scope: str):
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    # Select files before discovery: an AI import error must not block news.
    for path in sorted(tests.glob('test*.py')):
        is_ai = fnmatch(path.name, 'test_ai_*.py')
        if scope == 'news' and is_ai or scope == 'ai' and not is_ai:
            continue
        suite.addTests(loader.discover(str(tests), pattern=path.name))
    return suite


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scope', choices=('news', 'ai', 'all'))
    parser.add_argument('--tests', type=Path, default=ROOT / 'tests')
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    suite = suite_for(args.tests.resolve(), args.scope)
    if not suite.countTestCases():
        parser.error('No tests selected; refusing an empty success')
    print('Check scope: ' + args.scope, flush=True)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
