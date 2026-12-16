
import os

from dotenv import load_dotenv

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import sessionmaker


def build_database_url() -> URL:

    load_dotenv()

    return URL.create(
        drivername="postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5433")),
        database=os.environ["POSTGRES_DB"]
    )


def create_database_engine() -> Engine:

    return create_engine(
        build_database_url(),
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
        pool_timeout=30,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,
        echo=False
    )


def create_session_factory(engine: Engine):

    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False
    )


def check_connection(engine: Engine) -> bool:

    with engine.connect() as connection:

        result = connection.execute(
            text("SELECT 1")
        )

        return result.scalar_one() == 1
