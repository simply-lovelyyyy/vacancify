"""Локальный PostgreSQL без Docker (через pgserver) — только для разработки и тестов.

    uv run python scripts/devdb.py          # запустить и напечатать DATABASE_URL
    uv run python scripts/devdb.py stop     # остановить

В docker-compose используется обычный Postgres, этот скрипт там не нужен.
"""

import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pgserver

DATA_DIR = Path(__file__).resolve().parent.parent / ".devdb"
DB_NAME = "vacancy_hub"


def asyncpg_url(server: Any, db: str) -> str:
    socket_dir = server.get_uri().split("host=", 1)[1]
    return f"postgresql+asyncpg://postgres@/{db}?host={quote(socket_dir)}"


def ensure_database(server: Any, db: str) -> None:
    exists = server.psql(f"SELECT 1 FROM pg_database WHERE datname = '{db}';")
    if "1 row" not in exists:
        server.psql(f"CREATE DATABASE {db};")


def main() -> None:
    if sys.argv[1:] == ["stop"]:
        pgserver.get_server(  # type: ignore[attr-defined]
            DATA_DIR, cleanup_mode="stop"
        )  # остановится при выходе
        print("stopped")
        return
    server = pgserver.get_server(  # type: ignore[attr-defined]
        DATA_DIR, cleanup_mode=None
    )
    ensure_database(server, DB_NAME)
    print(asyncpg_url(server, DB_NAME))


if __name__ == "__main__":
    main()
