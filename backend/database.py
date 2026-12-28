"""PostgreSQL connection."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL


def driver_url(url: str) -> str:
    """Hosting providers give postgres:// links; SQLAlchemy needs the driver name."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is required. See .env.example")

# pool_pre_ping replaces connections that Neon closed while idle.
engine = create_engine(driver_url(DATABASE_URL), pool_pre_ping=True, pool_size=5, max_overflow=5,
                       connect_args={"connect_timeout": 10, "prepare_threshold": None})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """One session per request. Anything not committed is rolled back."""
    with SessionLocal() as db:
        yield db
