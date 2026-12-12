import sys

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import DATABASE_URL, TIMEWEB_WSGI

sqlite_options = {}
if TIMEWEB_WSGI and sys.platform == 'linux' and DATABASE_URL.startswith('sqlite'):
    import pysqlite3
    sqlite_options['module'] = pysqlite3

engine = create_engine(DATABASE_URL, **sqlite_options, connect_args={'check_same_thread': False, 'timeout': 15} if DATABASE_URL.startswith('sqlite') else {}, pool_pre_ping=True)
if DATABASE_URL.startswith('sqlite'):
    @event.listens_for(engine, 'connect')
    def sqlite_fk(conn, record):
        conn.execute('PRAGMA foreign_keys=ON')
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
class Base(DeclarativeBase):
    pass

def get_db():
    with SessionLocal() as db:
        yield db
