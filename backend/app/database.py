"""Database configuration and session management."""
import os
import time

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://wishlist:wishlist@db:5432/wishlist",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def wait_for_db(max_retries: int = 30, delay: float = 2.0) -> None:
    """Block until the database accepts connections (useful on first boot)."""
    for attempt in range(1, max_retries + 1):
        try:
            with engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            print(f"[db] Connection established (attempt {attempt}).", flush=True)
            return
        except OperationalError as exc:
            print(
                f"[db] Not ready yet (attempt {attempt}/{max_retries}): {exc.__class__.__name__}",
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("Database connection could not be established.")


def get_db():
    """FastAPI dependency that yields a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
