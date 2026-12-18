import json
import hashlib
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from .paths import data_dir, runs_dir


def review_key(result, index):
    """Bind private listening feedback to one word and its exact evidence."""
    if result.get("text_comparison", {}).get("matched") is False:
        return None
    phones = [p for p in result.get("phonemes", []) + result.get("phone_hypotheses", [])
              if p.get("word_index") == index and p.get("edits") and p.get("supported_distance") is not None
              and p.get("alternative") != "whole"]
    if not phones or not 0 <= index < len(result.get("words", [])) or not result.get("recording_fingerprint"):
        return None
    data = [result["recording_fingerprint"], result.get("transcript"), result.get("reference"),
            index, result["words"][index]["text"], phones]
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Store:
    def __init__(self):
        self.path = data_dir() / "history.sqlite3"
        with self.connect() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY, created TEXT NOT NULL, name TEXT NOT NULL,
                reference_key TEXT NOT NULL, result TEXT NOT NULL)""")
            connection.execute("""CREATE TABLE IF NOT EXISTS vocabulary (
                word TEXT PRIMARY KEY COLLATE NOCASE, context TEXT NOT NULL, created TEXT NOT NULL)""")
            connection.execute("""CREATE TABLE IF NOT EXISTS listening_reviews (
                analysis_id TEXT NOT NULL, word_index INTEGER NOT NULL, evidence_key TEXT NOT NULL,
                answer TEXT NOT NULL, PRIMARY KEY (analysis_id, word_index))""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def save(self, result):
        reference_key = " ".join(result.get("reference", "").lower().split())
        with self.connect() as connection:
            connection.execute("INSERT OR REPLACE INTO analyses VALUES (?,?,?,?,?)",
                               (result["id"], result["created"], result["audio"]["name"],
                                reference_key, json.dumps(result, ensure_ascii=False, allow_nan=False)))
            for index, key in connection.execute(
                    "SELECT word_index,evidence_key FROM listening_reviews WHERE analysis_id=?", (result["id"],)).fetchall():
                if key != review_key(result, index):
                    connection.execute("DELETE FROM listening_reviews WHERE analysis_id=? AND word_index=?",
                                       (result["id"], index))

    def listening_answer(self, result, index):
        with self.connect() as connection:
            row = connection.execute(
                "SELECT answer FROM listening_reviews WHERE analysis_id=? AND word_index=? AND evidence_key=?",
                (result["id"], index, review_key(result, index))).fetchone()
        return row[0] if row else None

    def set_listening_answer(self, result, index, answer):
        if answer not in (None, "heard", "not_heard", "unsure"):
            raise ValueError("Invalid listening answer")
        key = review_key(result, index)
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT result FROM analyses WHERE id=?", (result["id"],)).fetchone()
            if not row or not key or key != review_key(json.loads(row[0]), index):
                return False
            if answer is None:
                connection.execute("DELETE FROM listening_reviews WHERE analysis_id=? AND word_index=?",
                                   (result["id"], index))
            else:
                connection.execute("INSERT OR REPLACE INTO listening_reviews VALUES (?,?,?,?)",
                                   (result["id"], index, key, answer))
        return True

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
            connection.execute("DELETE FROM listening_reviews WHERE analysis_id=?", (identity,))
            connection.execute("DELETE FROM analyses WHERE id=?", (identity,))

    def save_vocabulary(self, word, context):
        with self.connect() as connection:
            connection.execute("INSERT OR REPLACE INTO vocabulary VALUES(?,?,?)",
                               (word.lower().strip(), context, datetime.now().astimezone().isoformat(timespec="seconds")))

    def vocabulary(self):
        with self.connect() as connection:
            return connection.execute("SELECT word,context,created FROM vocabulary ORDER BY created DESC").fetchall()
