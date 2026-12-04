"""Rebuild the offline dictionary from fixed, verified upstream sources."""
import csv
import json
import sqlite3
import shutil
from pathlib import Path

from .models import digest, download_file
SOURCES = {
    "ecdict": ("https://raw.githubusercontent.com/skywind3000/ECDICT/39cfb9672c0906b63569e0453c2e6abfb9ab182a/ecdict.csv", "ecdict.csv"),
    "ecdict_license": ("https://raw.githubusercontent.com/skywind3000/ECDICT/39cfb9672c0906b63569e0453c2e6abfb9ab182a/LICENSE", "ECDICT-LICENSE.txt"),
    "cmu": ("https://raw.githubusercontent.com/cmusphinx/cmudict/74790861f652b15e4ac49015a90074ad62a27690/cmudict.dict", "cmudict.dict"),
    "cmu_license": ("https://raw.githubusercontent.com/cmusphinx/cmudict/74790861f652b15e4ac49015a90074ad62a27690/LICENSE", "CMUDICT-LICENSE.txt"),
}


def build(target, cache, source=None, progress=lambda *args: None):
    target, cache = Path(target), Path(cache)
    pins = json.loads((Path(__file__).parent / "assets" / "lexicon-sources.json").read_text("utf8"))
    cache.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    provenance = {}
    for key, (url, name) in SOURCES.items():
        path = cache / name
        expected = pins[key]["sha256"]
        if source:
            candidate = Path(source) / name
            if not candidate.is_file() or digest(candidate) != expected:
                raise ValueError(f"Dictionary source checksum mismatch: {name}")
            if candidate.resolve() != path.resolve():
                shutil.copy2(candidate, path)
        elif not path.exists() or digest(path) != expected:
            download_file(url, path, progress, "Dictionary / " + name, expected)
        if digest(path) != expected:
            raise ValueError(f"Dictionary checksum mismatch: {name}")
        provenance[key] = {"url": url, "sha256": expected}
    progress("Build dictionary", "ECDICT + CMUdict", None)
    temporary = target.with_suffix(".build.sqlite3")
    temporary.unlink(missing_ok=True)
    with sqlite3.connect(temporary) as db:
        db.executescript("""
        PRAGMA journal_mode=OFF;
        CREATE TABLE entries(word TEXT PRIMARY KEY COLLATE NOCASE, phonetic TEXT, definition TEXT,
                             translation TEXT, pos TEXT, exchange TEXT);
        CREATE TABLE variants(form TEXT COLLATE NOCASE, lemma TEXT COLLATE NOCASE);
        CREATE TABLE pronunciations(word TEXT PRIMARY KEY COLLATE NOCASE, variants TEXT);
        """)
        csv.field_size_limit(2 * 1024 * 1024)
        rows, variants = [], []
        with (cache / "ecdict.csv").open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                word = row["word"].strip().lower()
                if not word:
                    continue
                rows.append((word, row["phonetic"], row["definition"].replace("\\n", "\n"),
                             row["translation"].replace("\\n", "\n"), row["pos"], row["exchange"]))
                for item in row["exchange"].split("/"):
                    if ":" not in item:
                        continue
                    key, value = item.split(":", 1)
                    if key in ("p", "d", "i", "3", "s", "r", "t"):
                        variants.append((value.lower(), word))
                    elif key == "0":
                        variants.append((word, value.lower()))
                if len(rows) >= 10000:
                    db.executemany("INSERT OR IGNORE INTO entries VALUES(?,?,?,?,?,?)", rows)
                    db.executemany("INSERT INTO variants VALUES(?,?)", variants)
                    rows.clear()
                    variants.clear()
        db.executemany("INSERT OR IGNORE INTO entries VALUES(?,?,?,?,?,?)", rows)
        db.executemany("INSERT INTO variants VALUES(?,?)", variants)
        db.execute("CREATE INDEX variants_form ON variants(form)")
        cmu = {}
        for line in (cache / "cmudict.dict").read_text("utf-8").splitlines():
            if not line or line.startswith(";;;"):
                continue
            word, *phones = line.split()
            word = word.split("(")[0].lower()
            if "#" in phones:
                phones = phones[:phones.index("#")]
            cmu.setdefault(word, []).append(phones)
        db.executemany("INSERT INTO pronunciations VALUES(?,?)",
                       [(word, json.dumps(phones)) for word, phones in cmu.items()])
        provenance["entries"] = db.execute("SELECT count(*) FROM entries").fetchone()[0]
        provenance["pronunciations"] = len(cmu)
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Dictionary integrity check failed; previous index was preserved")
    db.close()
    temporary.replace(target)
    target.with_suffix(".sources.json").write_text(json.dumps(provenance, indent=2), "utf8")
    progress("Dictionary ready", f"{provenance['entries']} entries", 1)
