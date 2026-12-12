"""Initialize the existing Bizit schema outside Apache and run one Telegram cron poll."""
import argparse
import asyncio
import sys

from sqlalchemy.engine import make_url

from app import config, telegram
from app.db import engine
from app.main import initialize_data
from app.services.oauth import origin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('init', 'telegram'))
    action = parser.parse_args().action
    if not config.TIMEWEB_WSGI or config.APP_ENV != 'production' or not origin().startswith('https://'):
        parser.error('Use the Timeweb production settings and a valid HTTPS origin.')
    if action == 'init':
        if make_url(config.DATABASE_URL).get_backend_name() != 'sqlite':
            parser.error('The Timeweb installer expects its local SQLite storage.')
        with engine.connect() as db:
            mode = db.exec_driver_sql('PRAGMA journal_mode=WAL').scalar_one()
            if mode != 'wal':
                parser.error('SQLite could not enable WAL on this storage.')
        initialize_data()
        print('Bizit database and registry are ready.')
        return 0
    active = telegram.settings()
    if not config.TELEGRAM_RUN_CRON or not active:
        parser.error('Enable Telegram cron and configure TELEGRAM_BOT_TOKEN and TELEGRAM_WEB_URL.')
    try:
        asyncio.run(telegram.run_once(active))
    except telegram.TelegramError as error:
        print(f'Telegram request failed (HTTP status {error.status or "unknown"}).', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
