"""
scripts/migrate_local_to_pg.py
==============================
One-shot copy of data/local.db (SQLite) into the database that db.py
resolves from DATABASE_URL — normally Neon Postgres.

This is the step that turns a laptop-only SQLite file into the shared
dataset behind both the Vercel app and the local Streamlit app.

Usage:
    DATABASE_URL='postgresql://...' python scripts/migrate_local_to_pg.py --dry-run
    DATABASE_URL='postgresql://...' python scripts/migrate_local_to_pg.py

Behaviour:
  - Idempotent. Rows already present (matched on the natural key in
    TABLE_KEYS) are skipped, so re-running is safe.
  - FK-safe order: users first, everything else after.
  - Resets Postgres identity sequences afterwards. Rows are inserted with
    their original ids, which leaves the sequence at 1 and makes the next
    app INSERT collide — this is the classic post-migration failure.
  - Refuses to run against SQLite, so it can never target the source.

`youtube_summaries` gets special handling: it exists in local.db, but the
youtube_db.py module that defines it is missing from the repo, so
db.init_all() cannot create it. Its schema is reflected from SQLite
instead. Pass --skip-youtube to leave it behind.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import (  # noqa: E402
    Column, Integer, MetaData, String, Table, Text, inspect, select, text,
)

import db as _db  # noqa: E402

SQLITE_PATH = "data/local.db"

# Copy order matters: users owns the FKs everything else points at.
TABLE_ORDER = [
    "users",
    "favorites",
    "password_reset_codes",
    "baseline_meta",
    "baseline_positions",
    "baseline_trades",
    "baseline_transfers",
    "trades",
    "youtube_summaries",
]

# Natural key per table — how we detect "this row is already there".
TABLE_KEYS: dict[str, tuple[str, ...]] = {
    "users":                ("id",),
    "favorites":            ("user_id", "ticker"),
    "password_reset_codes": ("id",),
    "baseline_meta":        ("user_id", "key"),
    "baseline_positions":   ("id",),
    "baseline_trades":      ("id",),
    "baseline_transfers":   ("id",),
    "trades":               ("id",),
    "youtube_summaries":    ("user_id", "video_id"),
}


def _coerce_row(payload: dict, target: Table) -> dict:
    """
    Convert SQLite's stringly-typed values into what the target expects.

    SQLite has no real date type, so every timestamp comes back as a
    string like '2026-05-28 18:00:38.171529+00:00' (or with a 'T'
    separator). Postgres and SQLAlchemy both reject that for a DateTime
    column, so parse it here. Anything unparseable is passed through
    untouched rather than guessed at — better a loud driver error than a
    silently wrong date.
    """
    out = {}
    for key, value in payload.items():
        col = target.columns.get(key)
        if col is None or value is None:
            out[key] = value
            continue
        pytype = getattr(col.type, "python_type", None)
        try:
            wants_dt = pytype in (datetime, date)
        except (AttributeError, NotImplementedError):
            wants_dt = False
        if wants_dt and isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
                out[key] = parsed.date() if pytype is date else parsed
                continue
            except ValueError:
                pass
        out[key] = value
    return out


def _sqlite_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return [r[0] for r in rows]


def _sqlite_rows(conn: sqlite3.Connection, table: str) -> list[dict]:
    conn.row_factory = sqlite3.Row
    cur = conn.execute(f'SELECT * FROM "{table}"')
    return [dict(r) for r in cur.fetchall()]


def _define_youtube_summaries(metadata: MetaData) -> Table:
    """
    Recreate the youtube_summaries schema by hand.

    Normally a table's definition comes from its *_db.py module, but
    youtube_db.py is not in the repo. Columns mirror what local.db holds
    so the 10 existing rows survive the move; when the module reappears,
    its own definition takes over.
    """
    return Table(
        "youtube_summaries", metadata,
        Column("user_id", Integer, nullable=False),
        Column("video_id", String(32), nullable=False),
        Column("title", Text),
        Column("url", Text),
        Column("published_at", String(32)),
        Column("summary_json", Text),
        Column("telegram_sent", Integer, server_default="0"),
        Column("created_at", Text),
    )


def _reset_sequences(engine, table_names: list[str]) -> list[str]:
    """
    Point each identity sequence past the largest existing id.

    Without this the next INSERT reuses id=1 and trips the primary key,
    because rows were inserted with explicit ids.
    """
    notes = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for tname in table_names:
            cols = {c["name"] for c in insp.get_columns(tname)}
            if "id" not in cols:
                continue
            row = conn.execute(
                text(f'SELECT COALESCE(MAX(id), 0) FROM "{tname}"')
            ).scalar_one()
            conn.execute(text(
                "SELECT setval("
                "  pg_get_serial_sequence(:t, 'id'), :v, true"
                ") WHERE pg_get_serial_sequence(:t, 'id') IS NOT NULL"
            ), {"t": tname, "v": max(int(row), 1)})
            notes.append(f"{tname}.id -> {row}")
    return notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="Report what would be copied, write nothing.")
    ap.add_argument("--skip-youtube", action="store_true",
                    help="Leave youtube_summaries behind.")
    ap.add_argument("--sqlite", default=SQLITE_PATH,
                    help=f"Source SQLite file (default: {SQLITE_PATH})")
    args = ap.parse_args()

    if not os.path.exists(args.sqlite):
        print(f"ERROR: source not found: {args.sqlite}")
        return 1

    engine = _db.get_engine()
    if engine.dialect.name == "sqlite":
        print("ERROR: DATABASE_URL is unset, so the target resolved to SQLite.")
        print("       Set DATABASE_URL to the Neon connection string first.")
        return 1

    print(f"Source: {args.sqlite}")
    print(f"Target: {engine.dialect.name} @ {engine.url.host}/{engine.url.database}")
    print(f"Mode:   {'DRY RUN — nothing will be written' if args.dry_run else 'WRITE'}")
    print()

    # Create the tables the app knows about. This runs even for a dry
    # run: create_all is checkfirst, so it is a no-op on an existing
    # database, and without it a dry run against a fresh Neon project
    # would reflect zero tables and report everything as "missing in
    # target" instead of previewing the actual copy.
    _db.init_all()

    sconn = sqlite3.connect(args.sqlite)
    present = set(_sqlite_tables(sconn))

    # youtube_summaries has no module, so define it before reflecting.
    extra_metadata = MetaData()
    want_youtube = ("youtube_summaries" in present) and not args.skip_youtube
    if want_youtube:
        yt = _define_youtube_summaries(extra_metadata)
        extra_metadata.create_all(engine, tables=[yt])

    target_meta = MetaData()
    target_meta.reflect(bind=engine)

    total_copied = total_skipped = 0
    touched: list[str] = []

    for tname in TABLE_ORDER:
        if tname not in present:
            continue
        if tname == "youtube_summaries" and not want_youtube:
            print(f"{tname:22} skipped (--skip-youtube)")
            continue

        rows = _sqlite_rows(sconn, tname)
        if not rows:
            print(f"{tname:22} 0 rows in source — nothing to do")
            continue

        target = target_meta.tables.get(tname)
        if target is None:
            print(f"{tname:22} WARNING: missing in target, skipped")
            continue

        keys = TABLE_KEYS.get(tname, tuple(rows[0].keys()))
        tcols = {c.name for c in target.columns}

        # Drop source columns the target does not have, so a schema that
        # drifted forward does not abort the whole migration.
        dropped = {k for k in rows[0] if k not in tcols}
        if dropped:
            print(f"{tname:22} note: ignoring source-only columns {sorted(dropped)}")

        copied = skipped = 0
        with engine.begin() as conn:
            existing = set()
            if all(k in tcols for k in keys):
                for r in conn.execute(select(*[target.c[k] for k in keys])):
                    existing.add(tuple(r))

            for row in rows:
                payload = {k: v for k, v in row.items() if k in tcols}
                ident = tuple(row[k] for k in keys) if all(k in row for k in keys) else None
                if ident is not None and ident in existing:
                    skipped += 1
                    continue
                if not args.dry_run:
                    conn.execute(target.insert().values(**_coerce_row(payload, target)))
                copied += 1

        verb = "would copy" if args.dry_run else "copied"
        print(f"{tname:22} {verb} {copied:>4}   already present {skipped:>4}   "
              f"(source total {len(rows)})")
        total_copied += copied
        total_skipped += skipped
        touched.append(tname)

    sconn.close()

    print()
    print(f"TOTAL {'would copy' if args.dry_run else 'copied'}: {total_copied}"
          f"   skipped as duplicates: {total_skipped}")

    if args.dry_run:
        print("\nDry run — nothing written. Re-run without --dry-run to apply.")
        return 0

    notes = _reset_sequences(engine, touched)
    if notes:
        print("\nIdentity sequences reset:")
        for n in notes:
            print(f"  {n}")

    print("\nDone. Verify with the local Streamlit app pointed at the same "
          "DATABASE_URL before deleting anything.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
