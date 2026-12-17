"""Optional offline equivalents of a verdict cache and a snapshot bucket."""
import hashlib
import json
from pathlib import Path
import sqlite3
import time

TTL_SECONDS = 3600


class LocalState:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.snapshots = self.root / "snapshots"
        self.snapshots.mkdir(mode=0o700, exist_ok=True)
        self.database = self.root / "verdicts.sqlite3"
        with sqlite3.connect(self.database) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, expires INTEGER, payload TEXT)")

    def get(self, key):
        with sqlite3.connect(self.database) as conn:
            conn.execute("DELETE FROM cache WHERE expires <= ?", (int(time.time()),))
            row = conn.execute("SELECT payload FROM cache WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def record(self, verdict, cache_key=None):
        # Keep the evidence displayed to the user, not the underlying page bytes.
        payload = json.dumps(verdict, ensure_ascii=True, sort_keys=True, indent=2)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        path = self.snapshots / f"{digest}.json"
        if not path.exists():
            path.write_text(payload + "\n", encoding="utf-8")
        if cache_key and not verdict["acquisition_notes"]:
            with sqlite3.connect(self.database) as conn:
                conn.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (cache_key, int(time.time()) + TTL_SECONDS, payload))


def key_for(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
