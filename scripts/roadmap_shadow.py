"""Build a shadow report from the local synthetic database."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cutoff', help='Repeat a report at the same ISO 8601 cutoff, with timezone')
    args = parser.parse_args()
    cutoff = datetime.fromisoformat(args.cutoff) if args.cutoff else datetime.now(timezone.utc)
    if cutoff.tzinfo is None:
        parser.error('Cutoff must include a timezone')
    demo_db = Path(__file__).resolve().parents[1] / '.local' / 'roadmap-demo.db'
    if not demo_db.is_file():
        parser.error('The previously created synthetic database was not found')
    os.environ.update(DATABASE_URL='sqlite:///' + demo_db.as_posix(), APP_ENV='development',
                      BIZIT_LOCAL_DEMO='true', BIZIT_ROADMAP_STAGE='7', POLZA_API_KEY='',
                      TELEGRAM_BOT_TOKEN='')
    from app.db import SessionLocal
    from app.roadmap.reputation import train_shadow

    with SessionLocal() as db:
        report = train_shadow(db, cutoff.astimezone(timezone.utc).replace(tzinfo=None))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
