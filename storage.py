"""SQLite persistence. Recommendation runs keep their own evidence snapshots."""
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3

from demo import validate_catalog

ROOT = Path(__file__).resolve().parent
STATE = Path(os.environ.get("HUYOU_DATA_DIR") or ROOT / ".runtime")
PREVIOUS_CATALOG = ROOT / "data" / "places_v6.jsonl"
CURRENT_CATALOG = ROOT / "data" / "places_20261206.jsonl"


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def trip_key(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


@contextmanager
def connection():
    STATE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(STATE / "trips.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


@lru_cache(maxsize=2)
def bundled_catalog(path):
    rows, errors = validate_catalog(path.read_text(encoding="utf-8-sig"))
    if errors:
        raise ValueError("；".join(errors))
    return {row["place_id"]: row for row in rows}


def upgrade_catalog(db):
    version = CURRENT_CATALOG.stem
    if db.execute("SELECT 1 FROM catalog_updates WHERE version=?", (version,)).fetchone():
        return
    previous = bundled_catalog(PREVIOUS_CATALOG)
    installed = {r["id"]: json.loads(r["payload"]) for r in db.execute("SELECT * FROM places_v6")}
    updates = []
    for pid, new in bundled_catalog(CURRENT_CATALOG).items():
        current = installed.get(pid)
        if current is None:
            updates.append(new)
            continue
        # Keep local edits; adopt the revision for fields still at their old seed value.
        old = previous.get(pid, {})
        merged = {**new, **{k: v for k, v in current.items() if k != "attributes" and v != old.get(k)}}
        merged["attributes"] = {**new["attributes"], **{
            k: v for k, v in current["attributes"].items() if v != old.get("attributes", {}).get(k)
        }}
        updates.append(merged)
    put_places(db, updates)
    db.execute("INSERT INTO catalog_updates(version) VALUES (?)", (version,))


def initialize():
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS places_v6 (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS catalog_updates (version TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS trips (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, last_run INTEGER);
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, trip_id TEXT NOT NULL REFERENCES trips(id),
                profile TEXT NOT NULL, results TEXT NOT NULL,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS feedback (
                run_id INTEGER REFERENCES runs(id), place_id TEXT, value TEXT NOT NULL,
                PRIMARY KEY (run_id, place_id));
            CREATE TABLE IF NOT EXISTS run_analysis (
                run_id INTEGER PRIMARY KEY REFERENCES runs(id), payload TEXT NOT NULL);
        """)
        db.execute("BEGIN IMMEDIATE")
        upgrade_catalog(db)
        key_file = STATE / "admin_key.txt"
        if not os.environ.get("HUYOU_ADMIN_KEY") and not key_file.exists():
            key_file.write_text(secrets.token_urlsafe(16), encoding="utf-8")


def admin_key():
    return os.environ.get("HUYOU_ADMIN_KEY") or (STATE / "admin_key.txt").read_text(encoding="utf-8").strip()


def put_places(db, rows):
    db.executemany("INSERT INTO places_v6 VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                   [(r["place_id"], dump(r)) for r in rows])


def catalog():
    with connection() as db:
        return [json.loads(r[0]) for r in db.execute("SELECT payload FROM places_v6 ORDER BY id")]


def load_trip(code):
    with connection() as db:
        row = db.execute("SELECT payload,last_run FROM trips WHERE id=?", (trip_key(code),)).fetchone()
        return (json.loads(row[0]), row[1]) if row else (None, None)


def save_trip(code, payload, results=None, *, ranking_profile=None):
    with connection() as db:
        key = trip_key(code)
        db.execute("INSERT INTO trips(id,payload) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET "
                   "payload=excluded.payload,last_run=NULL", (key, dump(payload)))
        if results is not None:
            run = db.execute("INSERT INTO runs(trip_id,profile,results) VALUES (?,?,?)",
                             (key, dump(payload["profile"] if ranking_profile is None else ranking_profile),
                              dump(results))).lastrowid
            db.execute("UPDATE trips SET last_run=? WHERE id=?", (run, key))


def load_run(code, run):
    with connection() as db:
        row = db.execute("SELECT results FROM runs WHERE id=? AND trip_id=?", (run, trip_key(code))).fetchone()
        if not row:
            return [], {}
        votes = dict(db.execute("SELECT place_id,value FROM feedback WHERE run_id=?", (run,)))
        return json.loads(row[0]), votes


def save_interpretation(code, raw, reading):
    with connection() as db:
        db.execute("UPDATE trips SET payload=json_set(payload,'$.interpretation',json(?)) "
                   "WHERE id=? AND json_extract(payload,'$.raw')=?", (dump(reading), trip_key(code), raw))


def load_analysis(code, run):
    with connection() as db:
        row = db.execute("SELECT a.payload FROM run_analysis a JOIN runs r ON a.run_id=r.id "
                         "WHERE r.id=? AND r.trip_id=?", (run, trip_key(code))).fetchone()
        return json.loads(row[0]) if row else None


def save_analysis(code, run, analysis):
    with connection() as db:
        db.execute("INSERT OR IGNORE INTO run_analysis(run_id,payload) "
                   "SELECT id,? FROM runs WHERE id=? AND trip_id=?", (dump(analysis), run, trip_key(code)))


def save_feedback(code, run, place_id, value):
    with connection() as db:
        if not value:
            db.execute("DELETE FROM feedback WHERE run_id=? AND place_id=? "
                       "AND EXISTS(SELECT 1 FROM runs WHERE id=? AND trip_id=?)",
                       (run, place_id, run, trip_key(code)))
            return
        db.execute("""INSERT INTO feedback(run_id,place_id,value)
                   SELECT id,?,? FROM runs WHERE id=? AND trip_id=?
                   ON CONFLICT(run_id,place_id) DO UPDATE SET value=excluded.value""",
                   (place_id, value, run, trip_key(code)))
