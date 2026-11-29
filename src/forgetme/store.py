"""Private local persistence. Connections are short lived and safe for TUI workers."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Candidate, OBSERVATIONS, Profile, REQUEST_STATES, canonical_url, clean_text


def now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(value: datetime | None = None) -> str:
    return (value or now()).isoformat(timespec="seconds")


def private_dir(path: Path) -> Path:
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise ValueError("The private data directory cannot be a symbolic link.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def private_write(path: Path, text: str) -> None:
    if path.is_symlink():
        raise ValueError("Private files cannot be symbolic links.")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w") as output:
        os.fchmod(output.fileno(), 0o600)
        output.write(text)


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = private_dir(data_dir)
        self.path = self.data_dir / "forgetme.sqlite3"
        legacy = self.data_dir / "unexist.sqlite3"
        if not self.path.exists() and not self.path.is_symlink() and (legacy.exists() or legacy.is_symlink()):
            # Reuse existing history in place; a brand change must not reset it.
            self.path = legacy
        if self.path.is_symlink():
            raise ValueError("The database cannot be a symbolic link.")
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS listings (
                    id INTEGER PRIMARY KEY, site_id TEXT NOT NULL, url TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL DEFAULT '',
                    match_status TEXT NOT NULL DEFAULT 'candidate',
                    request_status TEXT NOT NULL DEFAULT 'not_started', submitted_at TEXT,
                    observation TEXT, observed_at TEXT, observation_source TEXT,
                    due_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    UNIQUE(site_id, url)
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL,
                    kind TEXT NOT NULL, source TEXT NOT NULL, at TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS scans (
                    id INTEGER PRIMARY KEY, site_id TEXT NOT NULL, started_at TEXT NOT NULL,
                    finished_at TEXT, outcome TEXT NOT NULL DEFAULT 'incomplete',
                    candidate_count INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS probes (
                    site_id TEXT NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL,
                    outcome TEXT NOT NULL, PRIMARY KEY(site_id, kind)
                );
                PRAGMA user_version = 1;
            """)

    @contextmanager
    def connection(self):
        if self.path.is_symlink():
            raise ValueError("The database cannot be a symbolic link.")
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get_setting(self, key: str, default=None):
        with self.connection() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value) -> None:
        with self.connection() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    def profile(self) -> Profile | None:
        value = self.get_setting("profile")
        return Profile(**value) if value else None

    def save_profile(self, profile: Profile) -> None:
        self.set_setting("profile", profile.to_dict())

    def reminders(self) -> tuple[int, int, int]:
        return tuple(self.get_setting("reminders", [7, 30, 90]))

    def set_reminders(self, first: int, second: int, recurring: int) -> None:
        if not 0 < first < second <= 365 or not 1 <= recurring <= 365:
            raise ValueError("Use 0 < first < second <= 365 and a recurring interval of 1–365 days.")
        self.set_setting("reminders", [first, second, recurring])

    def add_candidate(self, site_id: str, candidate: Candidate, source: str = "automatic") -> int:
        url = canonical_url(candidate.url)
        at = stamp()
        with self.connection() as db:
            existing = db.execute("SELECT id FROM listings WHERE site_id=? AND url=?", (site_id, url)).fetchone()
            if existing:
                # Preserve rejections, confirmations and prior observations across rescans.
                return existing[0]
            row = db.execute("""INSERT INTO listings
                (site_id,url,label,evidence,created_at,updated_at) VALUES (?,?,?,?,?,?)""",
                (site_id, url, clean_text(candidate.label, 200), clean_text(candidate.evidence), at, at))
            listing_id = row.lastrowid
            db.execute("INSERT INTO events (listing_id,kind,source,at) VALUES (?,?,?,?)",
                       (listing_id, "candidate_added", source, at))
        return listing_id

    def listing(self, listing_id: int) -> dict:
        with self.connection() as db:
            row = db.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
        if not row:
            raise ValueError("Listing not found.")
        return dict(row)

    def listings(self, *, include_rejected: bool = False, due_only: bool = False) -> list[dict]:
        where, args = [], []
        if not include_rejected:
            where.append("match_status != 'rejected'")
        if due_only:
            where.append("due_at IS NOT NULL AND due_at <= ?")
            args.append(stamp())
        sql = "SELECT * FROM listings" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id"
        with self.connection() as db:
            return [dict(row) for row in db.execute(sql, args)]

    def review(self, listing_id: int, decision: str) -> None:
        if decision not in {"confirmed", "rejected", "candidate"}:
            raise ValueError("Choose confirmed, rejected or candidate.")
        listing = self.listing(listing_id)
        if decision != "confirmed" and listing["request_status"] != "not_started":
            raise ValueError("A listing with removal history must stay confirmed.")
        at = stamp()
        with self.connection() as db:
            db.execute("UPDATE listings SET match_status=?, updated_at=? WHERE id=?", (decision, at, listing_id))
            if decision == "rejected":
                db.execute("UPDATE listings SET label='',evidence='' WHERE id=?", (listing_id,))
            db.execute("INSERT INTO events (listing_id,kind,source,at) VALUES (?,?,?,?)",
                       (listing_id, "match_" + decision, "user", at))

    def record_request(self, listing_id: int, status: str) -> None:
        if status not in REQUEST_STATES or status == "not_started":
            raise ValueError("Choose submitted, verification_needed or broker_completed.")
        row = self.listing(listing_id)
        if row["match_status"] != "confirmed":
            raise ValueError("Confirm that the listing is yours before recording a removal request.")
        at = now()
        submitted = stamp(at) if status == "submitted" else (row["submitted_at"] or stamp(at))
        due = row["due_at"] or stamp(datetime.fromisoformat(submitted) + timedelta(days=self.reminders()[0]))
        if status == "submitted":
            due = stamp(at + timedelta(days=self.reminders()[0]))
        if status == "broker_completed":
            due = stamp(at)  # The broker's statement is an invitation to check, not an absence observation.
        with self.connection() as db:
            db.execute("UPDATE listings SET request_status=?,submitted_at=?,due_at=?,updated_at=? WHERE id=?",
                       (status, submitted, due, stamp(at), listing_id))
            db.execute("INSERT INTO events (listing_id,kind,source,at) VALUES (?,?,?,?)",
                       (listing_id, "request_" + status, "user", stamp(at)))

    def record_observation(self, listing_id: int, observation: str, source: str) -> None:
        if observation not in OBSERVATIONS or source not in {"user", "automatic"}:
            raise ValueError("Invalid observation or evidence source.")
        row = self.listing(listing_id)
        if row["match_status"] != "confirmed":
            raise ValueError("Confirm the listing before recording an observation.")
        at = now()
        first, second, recurring = self.reminders()
        if observation == "absent":
            due = at + timedelta(days=recurring)
        elif observation == "unresolved":
            due = at  # Failed checks must remain actionable.
        else:
            base = datetime.fromisoformat(row["submitted_at"]) if row["submitted_at"] else at
            due = next((base + timedelta(days=d) for d in (first, second) if base + timedelta(days=d) > at),
                       at + timedelta(days=recurring))
        with self.connection() as db:
            db.execute("""UPDATE listings SET observation=?,observed_at=?,observation_source=?,
                due_at=?,updated_at=? WHERE id=?""", (observation, stamp(at), source, stamp(due), stamp(at), listing_id))
            db.execute("INSERT INTO events (listing_id,kind,source,at) VALUES (?,?,?,?)",
                       (listing_id, "observed_" + observation, source, stamp(at)))

    def history(self, listing_id: int) -> list[dict]:
        with self.connection() as db:
            return [dict(row) for row in db.execute("SELECT * FROM events WHERE listing_id=? ORDER BY id", (listing_id,))]

    def start_scan(self, site_id: str) -> int:
        with self.connection() as db:
            return db.execute("INSERT INTO scans (site_id,started_at) VALUES (?,?)", (site_id, stamp())).lastrowid

    def finish_scan(self, scan_id: int, outcome: str, count: int, detail: str) -> None:
        # Only application-generated, non-personal explanations belong in scan diagnostics.
        with self.connection() as db:
            db.execute("UPDATE scans SET finished_at=?,outcome=?,candidate_count=?,detail=? WHERE id=?",
                       (stamp(), outcome, count, clean_text(detail, 200), scan_id))

    def latest_scans(self) -> dict[str, dict]:
        with self.connection() as db:
            rows = db.execute("SELECT * FROM scans WHERE id IN (SELECT MAX(id) FROM scans GROUP BY site_id)")
            return {row["site_id"]: dict(row) for row in rows}

    def record_probe(self, site_id: str, kind: str, outcome: str) -> None:
        with self.connection() as db:
            db.execute("INSERT OR REPLACE INTO probes VALUES (?,?,?,?)", (site_id, kind, stamp(), outcome))

    def probes(self) -> dict[tuple[str, str], dict]:
        with self.connection() as db:
            return {(row["site_id"], row["kind"]): dict(row) for row in db.execute("SELECT * FROM probes")}
