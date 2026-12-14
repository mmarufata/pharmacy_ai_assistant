import os
from pathlib import Path
from contextlib import contextmanager
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / "db" / ".env"

load_dotenv(dotenv_path=ENV_PATH, override=False)


@lru_cache(maxsize=1)
def get_engine():
    database_url = os.environ.get("DATABASE_URL")

    if not database_url:
        raise RuntimeError("DATABASE_URL tanimli degil.")

    url = make_url(database_url)

    if url.get_backend_name() != "postgresql":
        raise RuntimeError("PostgreSQL baglantisi gerekli.")

    if url.username != "pharmacy_owner":
        raise RuntimeError("Gecersiz backend veritabani kullanicisi.")

    if url.database not in ("pharmacy_db", "pharmacy_test"):
        raise RuntimeError("Beklenmeyen veritabani adi.")

    return create_engine(
        url,
        pool_pre_ping=True,
        echo=False
    )


@contextmanager
def get_connection():
    with get_engine().begin() as connection:
        yield connection
