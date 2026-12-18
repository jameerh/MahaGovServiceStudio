from __future__ import annotations

import os
from pathlib import Path
import psycopg


def get_database_url() -> str:
    return os.environ.get(
        "MAHAGOV_PG_URL",
        "postgresql://postgres:postgres@localhost:5432/mahagov_studio",
    )


async def run_migrations(conn: psycopg.AsyncConnection) -> None:
    migrations_dir = Path(__file__).resolve().parent / "migrations"
    files = sorted(migrations_dir.glob("*.sql"))
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(90420301)")
        for idx, sql_path in enumerate(files, start=1):
            await conn.execute(sql_path.read_text(encoding="utf-8"))
            await conn.execute(
                "INSERT INTO schema_migrations(version) VALUES(%s) ON CONFLICT (version) DO NOTHING",
                (idx,),
            )
