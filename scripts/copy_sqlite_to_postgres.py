"""Copy an application snapshot to an empty PostgreSQL database at Alembic head."""
import argparse
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app import models
from app.config import DATABASE_URL

metadata = models.Base.metadata
OPTIONAL_SOURCE_TABLES = frozenset({
    'agreement_acceptances', 'oauth_agreements', 'password_resets', 'provider_site_drafts',
    'inbox_notices', 'deal_feedback', 'pilot_settlements', 'settlement_events', 'pilot_disputes', 'company_identities', 'dispatch_observations',
})
BATCH_SIZE = 200
TRANSFER_EXCLUDED = {'sessions', 'oauth_flows', 'oauth_agreements', 'telegram_pairings', 'password_resets', 'provider_site_drafts'}


def count(connection, table):
    return connection.scalar(select(func.count()).select_from(table))


def copy_snapshot(source, target):
    """Check all rows and foreign keys before committing the target transaction."""
    tables = metadata.sorted_tables
    with source.connect() as snapshot, target.begin() as destination:
        snapshot.exec_driver_sql('BEGIN')
        if list(snapshot.exec_driver_sql('PRAGMA quick_check')) != [('ok',)]:
            raise ValueError('SQLite quick_check failed')
        if snapshot.exec_driver_sql('PRAGMA foreign_key_check').first():
            raise ValueError('SQLite has broken foreign keys')
        inspector = inspect(snapshot)
        missing_optional = OPTIONAL_SOURCE_TABLES - set(inspector.get_table_names())
        for table in tables:
            if table.name in missing_optional:
                continue
            if not inspector.has_table(table.name):
                raise ValueError(f'Source table missing: {table.name}')
            if set(table.columns.keys()) - {col['name'] for col in inspector.get_columns(table.name)}:
                raise ValueError(f'Source columns missing: {table.name}')

        if destination.dialect.name == 'postgresql':
            # Block concurrent writes until the empty target is validated and populated.
            table_names = ', '.join(destination.dialect.identifier_preparer.format_table(table) for table in tables)
            destination.execute(text(f'LOCK TABLE {table_names} IN SHARE ROW EXCLUSIVE MODE'))
        if any(count(destination, table) for table in tables):
            raise ValueError('Target contains application data')

        counts = {}
        for table in tables:
            if table.name in TRANSFER_EXCLUDED or table.name in missing_optional:
                continue
            with snapshot.execute(select(table)) as result:
                for batch in result.mappings().partitions(BATCH_SIZE):
                    destination.execute(table.insert(), batch)
            counts[table.name] = count(snapshot, table)
            if count(destination, table) != counts[table.name]:
                raise ValueError(f'Row count mismatch: {table.name}')
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path, help='Backup of the SQLite database')
    args = parser.parse_args()
    path = args.snapshot.resolve()
    if not path.is_file():
        parser.error('SQLite snapshot does not exist')
    if not DATABASE_URL.startswith('postgresql+psycopg://'):
        parser.error('Set DATABASE_URL to the empty postgresql+psycopg database')
    source = create_engine(f'sqlite:///file:{quote(str(path), safe="/:")}?mode=ro&uri=true', hide_parameters=True)
    target = create_engine(DATABASE_URL, hide_parameters=True)
    try:
        try:
            from alembic.config import Config
            from alembic.migration import MigrationContext
            from alembic.script import ScriptDirectory

            migration_config = Config(Path(__file__).resolve().parents[1] / 'alembic.ini')
            head = set(ScriptDirectory.from_config(migration_config).get_heads())
            with target.connect() as connection:
                current = set(MigrationContext.configure(connection).get_current_heads())
            if current != head:
                raise ValueError('Target must be at Alembic head')
            counts = copy_snapshot(source, target)
        except ValueError as error:
            parser.exit(1, f'{error}\n')
        except SQLAlchemyError as error:
            parser.exit(1, f'Copy aborted: {type(error).__name__}. Check database access and schema.\n')
        print(f'Copied and verified {sum(counts.values())} rows across {len(counts)} application tables.')
        print('Existing browser sessions and pending authentication flows were excluded.')
    finally:
        source.dispose()
        target.dispose()


if __name__ == '__main__':
    main()
