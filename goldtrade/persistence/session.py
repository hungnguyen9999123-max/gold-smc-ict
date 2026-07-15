"""Database helpers for GoldTrade tables."""

from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from freqtrade.persistence.base import ModelBase


def ensure_goldtrade_tables(db_url: str):
    """Create GoldTrade tables in the target database."""
    from goldtrade.persistence import models  # noqa: F401

    engine = create_engine(db_url, future=True)
    ModelBase.metadata.create_all(engine)
    return engine


@lru_cache(maxsize=8)
def create_session_factory(db_url: str) -> sessionmaker[Session]:
    engine = ensure_goldtrade_tables(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
