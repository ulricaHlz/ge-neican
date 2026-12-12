import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
THEATER = '胡塞沙特战区'


def matches(rows, theater=THEATER):
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    # Execute the actual browser filter rather than a Python reimplementation.
    source = html.split('<script>', 1)[1].split('const el=', 1)[0]
    program = source + '\nconst input=JSON.parse(require("node:fs").readFileSync(0,"utf8"));' \
        + 'console.log(JSON.stringify(input.rows.map(n=>match(n,input.theater))));'
    result = subprocess.run(['node', '-e', program], input=json.dumps(dict(rows=rows, theater=theater)),
                            capture_output=True, text=True, encoding='utf-8', check=True)
    return json.loads(result.stdout)


class TheaterFilterTests(unittest.TestCase):
    def test_existing_untagged_news_and_period_topic_are_included(self):
        items = []
        for day in ('2026-11-29', '2026-12-05', '2026-12-06'):
            items.extend(json.loads((ROOT / f'data/{day}.json').read_text(encoding='utf-8'))['items'])
        ids = {'2026-11-29-gaza-isf', '20261205-saudi-yemen-escalation',
               '20261206-gaza-hamas-command-strike'}
        selected = [n for n in items if n.get('event_id') in ids]
        self.assertEqual(len(selected), 3)
        self.assertEqual(matches(selected), [True] * 3)
        weekly = json.loads((ROOT / 'data/period-seeds/7.json').read_text(encoding='utf-8'))['items']
        topic = next(n for n in weekly if n['event_id'] == '20261203-riyadh-houthi-missile')
        self.assertEqual(matches([topic]), [True])

    def test_scope_handles_tags_and_geography_without_broad_middle_east_matching(self):
        rows = [
            {'title': 'A development', 'theaters': ['胡塞沙特']},
            {'title': 'Public policy', 'countries': ['也门']},
            {'title': 'Gaza ceasefire talks'},
            {'title': 'Houthis issue a statement'},
            {'title': 'Yemen negotiations'},
            {'title': '沙特公布经济指标', 'countries': ['沙特阿拉伯']},
            {'title': '伊朗核谈判', 'theaters': ['美以伊']},
            {'title': '美国预算', 'background': '提及加沙及胡塞'},
            {'title': 'West Bank policy', 'countries': ['巴勒斯坦']},
        ]
        self.assertEqual(matches(rows), [True] * 5 + [False] * 4)

    def test_existing_theaters_and_button_label_remain(self):
        row = {'title': 'fixture', 'theaters': ['俄乌', '美以伊']}
        self.assertEqual(matches([row], '俄乌战区'), [True])
        self.assertEqual(matches([row], '美以伊战区'), [True])
        self.assertIn(THEATER, (ROOT / 'index.html').read_text(encoding='utf-8'))
