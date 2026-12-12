"""One-shot task. DDL, grants, seed rows and version marker commit together."""
import os
from pathlib import Path

import psycopg
from psycopg import sql


def migrate():
    with psycopg.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(32203155)")
        db.execute("CREATE TABLE IF NOT EXISTS schema_versions (version integer PRIMARY KEY)")
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='booking'").fetchone():
            db.execute("CREATE ROLE booking LOGIN")
        db.execute(sql.SQL("ALTER ROLE booking PASSWORD {}").format(sql.Literal(os.environ["BOOKING_PASSWORD"])))
        if not db.execute("SELECT 1 FROM schema_versions WHERE version=1").fetchone():
            db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            db.execute("INSERT INTO schema_versions VALUES (1)")
        if not db.execute("SELECT 1 FROM schema_versions WHERE version=2").fetchone():
            db.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS venue text NOT NULL DEFAULT ''")
            db.execute("INSERT INTO schema_versions VALUES (2)")
    print("Schema version 2 ready", flush=True)


if __name__ == "__main__":
    migrate()
