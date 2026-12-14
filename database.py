from pathlib import Path

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

from models import Base


DATABASE_PATH = Path(__file__).resolve().with_name("watch_next.sqlite3")
SQLITE_URL = URL.create("sqlite", database=str(DATABASE_PATH))

engine = create_engine(
    SQLITE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine)


def initialize_database():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
