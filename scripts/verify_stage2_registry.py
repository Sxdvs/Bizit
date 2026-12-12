"""Compare the existing catalog with the attached stage-2 SQLite, without network."""
import argparse
import json
import sqlite3
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def compare(sqlite_path):
    with sqlite3.connect(sqlite_path) as db:
        db.row_factory = sqlite3.Row
        rows = list(db.execute('SELECT * FROM companies'))
        attached = {r['id']: set() for r in rows}
        for ident, url in db.execute('SELECT company_id, url FROM source_cards JOIN source_links USING(card_id)'):
            attached[ident].add(url)
        card_count = db.execute('SELECT count(*) FROM source_cards').fetchone()[0]
        links_count = db.execute('SELECT count(*) FROM source_links').fetchone()[0]
        claims = {r['id']: {'verification':r['verification_status'], 'availability':r['availability_for_pilot']}
                  for r in rows}
    catalog = json.loads((ROOT/'data'/'registry.json').read_text(encoding='utf-8'))
    actual = {}
    for card in catalog:
        assert card['id'] not in actual, 'Duplicate ID'
        urls = (raw.split('](',1)[0] for raw in card['sources'])
        actual[card['id']] = {u for u in urls if urlsplit(u).scheme in ('http','https') and urlsplit(u).hostname}
        assert card['verification'] == 'unverified' and not card['registered']
        assert card['price_min_rub'] is None and card['available_days'] is None
    assert actual == attached, 'ID or URL sets differ'
    assert len(actual) == 78 and card_count == 102 and links_count == 217
    assert all(c['verification']=='unverified' and c['availability'] is None for c in claims.values())
    print(json.dumps({'unique_ids':len(actual),'source_cards':card_count,'source_link_rows':links_count,
        'id_and_url_sets_match':True,'example_ids':{ident:{'urls':sorted(actual[ident]),**claims[ident]} for ident in
        ('KUB-001','KUB-007','KUB-015','KUB-SEC-011')}},ensure_ascii=False,indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='Attached stage-2 ZIP or companies.sqlite')
    args = parser.parse_args()
    if args.source.suffix.lower() == '.zip':
        with zipfile.ZipFile(args.source) as archive, tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'companies.sqlite'
            path.write_bytes(archive.read('data/companies.sqlite'))
            compare(path)
    else:
        compare(args.source)


if __name__ == '__main__':
    main()
