"""Persist candidate metadata in a SQLite artifact; no full copyrighted text."""
import sqlite3,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];out=ROOT/'pilot-output'
with sqlite3.connect(out/'candidates.sqlite') as db:
    db.execute('CREATE TABLE IF NOT EXISTS candidates (id TEXT PRIMARY KEY, url TEXT, source_id TEXT, published TEXT, title TEXT, region TEXT)')
    rows=json.loads((out/'candidates.json').read_text())
    db.executemany('INSERT OR REPLACE INTO candidates VALUES (?,?,?,?,?,?)',[(x['id'],x['url'],x['source_id'],x['published'],x['title'],x['region']) for x in rows])
    print('STORE_REPORT',db.execute('SELECT count(*) FROM candidates').fetchone()[0])
