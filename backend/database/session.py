"""Engine/session factory. SQLite by default, PostgreSQL via DATABASE_URL."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database.models import Base

_engine = None
_Session = None


def init_db(url: str):
    global _engine, _Session
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    _engine = create_engine(url, **kwargs)
    Base.metadata.create_all(_engine)
    _Session = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def get_session():
    if _Session is None:
        raise RuntimeError("Database not initialised")
    return _Session()
