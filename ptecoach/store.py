import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from .paths import data_dir, runs_dir


class Store:
    def __init__(self):
        self.path = data_dir() / "history.sqlite3"
        with self.connect() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY, created TEXT NOT NULL, name TEXT NOT NULL,
                reference_key TEXT NOT NULL, result TEXT NOT NULL)""")
            connection.execute("""CREATE TABLE IF NOT EXISTS vocabulary (
                word TEXT PRIMARY KEY COLLATE NOCASE, context TEXT NOT NULL, created TEXT NOT NULL)""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def save(self, result):
        reference_key = " ".join(result.get("reference", "").lower().split())
        with self.connect() as connection:
            connection.execute("INSERT OR REPLACE INTO analyses VALUES (?,?,?,?,?)",
                               (result["id"], result["created"], result["audio"]["name"],
                                reference_key, json.dumps(result, ensure_ascii=False, allow_nan=False)))

    def list(self):
        with self.connect() as connection:
            return connection.execute("SELECT id,created,name FROM analyses ORDER BY created DESC").fetchall()

    def get(self, identity):
        with self.connect() as connection:
            row = connection.execute("SELECT result FROM analyses WHERE id=?", (identity,)).fetchone()
            return json.loads(row[0]) if row else None

    def recent(self, limit=100):
        with self.connect() as connection:
            rows = connection.execute("SELECT result FROM analyses ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def peers(self, result):
        key = " ".join(result.get("reference", "").lower().split())
        if not key:
            return []
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT result FROM analyses WHERE reference_key=? AND id<>? ORDER BY created DESC LIMIT 10",
                (key, result["id"])).fetchall()
        return [json.loads(row[0]) for row in rows]

    def delete(self, identity):
        root = runs_dir().resolve()
        folder = (root / identity).resolve()
        if folder.parent != root or folder == root:
            raise ValueError("历史目录校验失败。")
        # Never trust paths persisted in the result to choose what to delete.
        if folder.is_dir():
            shutil.rmtree(folder)
        with self.connect() as connection:
            connection.execute("DELETE FROM analyses WHERE id=?", (identity,))

    def save_vocabulary(self, word, context):
        with self.connect() as connection:
            connection.execute("INSERT OR REPLACE INTO vocabulary VALUES(?,?,?)",
                               (word.lower().strip(), context, datetime.now().astimezone().isoformat(timespec="seconds")))

    def vocabulary(self):
        with self.connect() as connection:
            return connection.execute("SELECT word,context,created FROM vocabulary ORDER BY created DESC").fetchall()
