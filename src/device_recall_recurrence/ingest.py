"""Move openFDA archives into a small public snapshot, and the snapshot into SQLite.

Archives are untrusted input: they are parsed as JSON straight from the zip
(nothing is extracted or executed) and only allow-listed fields survive.
Firm names, contact names, phone numbers and addresses are never stored.
"""
from __future__ import annotations

import codecs
import csv
import gzip
import hashlib
import io
import json
import sqlite3
import zipfile
from collections.abc import Iterator
from pathlib import Path

from .fetch import archive_name

CHUNK = 1 << 22
MAX_UNCOMPRESSED = 3_000_000_000
MAX_RECORD_CHARS = 64_000_000
RESULTS_KEY = '"results": ['

FIELDS = {
    "recall": ["product_res_number", "res_event_number", "firm_fei_number", "product_code",
               "event_date_initiated", "event_date_terminated", "root_cause_description"],
    "enforcement": ["recall_number", "classification"],
    "classification": ["product_code", "device_name", "medical_specialty_description"],
}


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def iter_results(path: Path) -> Iterator[dict]:
    """Yield items of the top-level "results" array without loading the whole file."""
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) != 1 or not members[0].filename.endswith(".json"):
            raise ValueError(f"{path.name}: expected exactly one JSON member")
        if members[0].file_size > MAX_UNCOMPRESSED:
            raise ValueError(f"{path.name}: uncompressed size over limit")
        with archive.open(members[0]) as raw:
            utf8, buf, eof = codecs.getincrementaldecoder("utf-8")(), "", False

            def fill() -> None:
                nonlocal buf, eof
                data = raw.read(CHUNK)
                eof = not data
                buf += utf8.decode(data, eof)

            while RESULTS_KEY not in buf:
                fill()
                if eof or len(buf) > MAX_RECORD_CHARS:
                    raise ValueError(f"{path.name}: results array not found")
            buf = buf.split(RESULTS_KEY, 1)[1]
            decoder, pos = json.JSONDecoder(), 0
            while True:
                while pos < len(buf) and buf[pos] in " \r\n\t,":
                    pos += 1
                if pos < len(buf) and buf[pos] == "]":
                    return
                try:
                    item, pos = decoder.raw_decode(buf, pos)
                except json.JSONDecodeError:
                    if eof or len(buf) - pos > MAX_RECORD_CHARS:
                        raise
                    buf, pos = buf[pos:], 0
                    fill()
                    continue
                yield item


def clean(value: object) -> str:
    return "" if value is None else " ".join(str(value).split())


def write_snapshot(raw_dir: Path, snapshot_dir: Path) -> None:
    """Reduce the archives to allow-listed columns as deterministic csv.gz files."""
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"source": "https://open.fda.gov/data/downloads/", "license": "CC0-1.0", "files": {}}
    for table, columns in FIELDS.items():
        archive = raw_dir / archive_name(table)
        rows = sorted([clean(r.get(c)) for c in columns] for r in iter_results(archive))
        text = io.StringIO()
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)
        target = snapshot_dir / f"{table}.csv.gz"
        target.write_bytes(gzip.compress(text.getvalue().encode(), mtime=0))
        manifest["files"][target.name] = {
            "rows": len(rows), "sha256": sha256(target), "derived_from_sha256": sha256(archive)}
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def load_snapshot(snapshot_dir: Path, db: Path) -> None:
    """Verify every snapshot file against the manifest and load it into SQLite."""
    manifest = json.loads((snapshot_dir / "manifest.json").read_text())
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    for table, columns in FIELDS.items():
        path = snapshot_dir / f"{table}.csv.gz"
        expected = manifest["files"][path.name]
        if sha256(path) != expected["sha256"]:
            raise ValueError(f"{path.name}: sha256 does not match manifest.json")
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            if next(reader) != columns:
                raise ValueError(f"{path.name}: unexpected columns")
            con.execute(f"CREATE TABLE raw_{table} ({', '.join(c + ' TEXT' for c in columns)})")
            con.executemany(
                f"INSERT INTO raw_{table} VALUES ({', '.join('?' * len(columns))})",  # noqa: S608 - constant names
                ([v or None for v in row] for row in reader),
            )
        loaded = con.execute(f"SELECT COUNT(*) FROM raw_{table}").fetchone()[0]  # noqa: S608 - constant names
        if loaded != expected["rows"]:
            raise ValueError(f"{path.name}: unexpected row count")
    con.execute("CREATE INDEX ix_enforcement ON raw_enforcement (recall_number)")
    con.execute("CREATE INDEX ix_classification ON raw_classification (product_code)")
    con.commit()
    con.close()
