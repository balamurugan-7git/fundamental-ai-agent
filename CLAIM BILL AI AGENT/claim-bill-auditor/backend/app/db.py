"""Database engine, session factory, and health check helper."""

from collections.abc import Generator
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def _prepare_sqlite_dir(database_url: str) -> None:
    """Create parent directory if using a file-based SQLite database."""
    prefix = "sqlite:///"
    if database_url.startswith(prefix) and ":memory:" not in database_url:
        db_file = Path(database_url.removeprefix(prefix))
        db_file.parent.mkdir(parents=True, exist_ok=True)


_prepare_sqlite_dir(settings.database_url)

# SQLite requires check_same_thread=False for FastAPI multi-request usage;
# PostgreSQL rejects that argument, so we pass it only for SQLite.
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped database session and ensure it closes after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_connection() -> bool:
    """Run a lightweight query to verify the database is reachable."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True


def init_db() -> None:
    """Import ORM models and create missing database tables."""
    import app.models  # noqa: F401  # Registers models with Base.metadata

    Base.metadata.create_all(bind=engine)
