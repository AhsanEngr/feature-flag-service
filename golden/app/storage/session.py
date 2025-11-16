from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from contextlib import contextmanager
import os
from app.storage.models import Base

DB_PATH = os.environ.get("FLAG_DB_PATH", "flags.sqlite")
engine = create_engine(f"sqlite:///{DB_PATH}", future=True)
# Prevent attribute expiration after commit to avoid DetachedInstanceError in responses
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True, expire_on_commit=False)

def init_db() -> None:
    Base.metadata.create_all(bind=engine)

@contextmanager
def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()

