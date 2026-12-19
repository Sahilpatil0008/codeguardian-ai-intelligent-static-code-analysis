"""
CodeGuardian AI - CVEfixes dataset download + prep (real data for the
Python and JavaScript models, Phase 7).

Source: https://zenodo.org/records/13118970 (concept DOI
10.5281/zenodo.4476563), CVEfixes v1.0.8 (Bhandari, Naseer, Moonen -
PROMISE '21): 12107 real CVE-fixing commits across 4249 open-source
projects, organised as a relational database (schema:
https://github.com/secureIT-project/CVEfixes/blob/main/Doc/DataDictionary.md).
Code under MIT, data under CC BY 4.0.

The only distribution is a single ~12.7GB zip containing a gzip-compressed
SQL dump (`Data/CVEfixes.sql.gz`) of the FULL database - every language
CVEfixes covers, not just Python/JS, and every table (CVE metadata, full
commit diffs, file-level before/after, method-level before/after). This
script downloads that zip (resumably - safe to Ctrl-C and re-run, or to
hand off between machines/sessions), rebuilds the SQLite database from the
dump, runs one query to pull ONLY Python/JavaScript method-level rows
(joined to their commit/project/CVE metadata so later training can do a
grouped-by-project split and a chronological split), writes a compact
Parquet file per language, then DELETES the zip, the extracted .sql and
the rebuilt .db - none of that ~15-25GB of raw data is meant to live in
this repo or survive past this script.

Labels (per the method_change table's own `before_change` flag):
  * before_change=1  -> the pre-fix function body          -> label 1 (vulnerable)
  * before_change=0  -> its SAME fix commit's after-twin    -> label 0 (clean, hard negative)
  * extra negatives: functions elsewhere in the same changed file that were
    NOT touched by the fix (parsed via this app's own tree-sitter packs,
    so they use the exact same function-boundary definition as the rest of
    the app) -> label 0 (clean, easy negative, for class balance)

Usage:
  python -m app.ml.data.prepare_cvefixes --download-only
      Just (resumably) fetch the zip. Safe to re-run after an interruption -
      it sends a Range request for whatever's already on disk. This is the
      exact command to run manually to resume a stalled download.

  python -m app.ml.data.prepare_cvefixes
      Download (if not already present), rebuild the SQLite database,
      extract Python + JavaScript, write Parquet, delete the raw data.

  python -m app.ml.data.prepare_cvefixes --db-path /path/to/CVEfixes.db
      Skip the zip/gunzip steps and query an already-built database
      (e.g. one you built yourself, or kept around with --keep-raw).

  python -m app.ml.data.prepare_cvefixes --keep-raw
      Do everything but skip the final deletion step (debugging only).
"""
from __future__ import annotations

import argparse
import hashlib
import gzip
import json
import re
import shutil
import socket
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from ...core.ast_parser import walk, node_text
from ...core.languages import detect_language

RAW_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "raw" / "cvefixes"
PROCESSED_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "processed"

ZENODO_RECORD = "13118970"
ZIP_URL = f"https://zenodo.org/api/records/{ZENODO_RECORD}/files/CVEfixes_v1.0.8.zip/content"
ZIP_NAME = "CVEfixes_v1.0.8.zip"
ZIP_SIZE = 12_708_711_268          # from the Zenodo record's own file listing - used as a sanity check, not trusted blindly
ZIP_PATH = RAW_DIR / ZIP_NAME
SQL_GZ_MEMBER = "Data/CVEfixes.sql.gz"
SQL_GZ_PATH = RAW_DIR / "CVEfixes.sql.gz"
SQL_PATH = RAW_DIR / "CVEfixes.sql"
DB_PATH = RAW_DIR / "CVEfixes.db"

# DB table's own language strings (programming_language column), not our internal ids
LANG_MAP = {"python": "Python", "javascript": "JavaScript"}

MIN_CHARS = 20
MAX_CHARS = 20_000
MAX_EXTRA_NEG_PER_FILE = 3   # cap on "unchanged function in the same file" negatives, so one huge file can't dominate

_WS_RE = re.compile(r"\s+")


# ------------------------------------------------------------- download (resumable)

def download_with_resume(url: str, dest: Path, expected_size: int | None = None,
                          max_retries: int = 50, chunk: int = 1 << 20) -> None:
    """Idempotent, resumable download: sends `Range: bytes=<already-on-disk>-`
    so re-running this after an interruption (wifi drop, sleep, Ctrl-C)
    continues instead of restarting. Retries transient network errors with
    backoff; gives up (raising) only after `max_retries` consecutive
    failures with no forward progress at all."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    attempt = 0
    last_size = -1
    t_start = time.time()
    bytes_at_start = dest.stat().st_size if dest.exists() else 0

    while True:
        have = dest.stat().st_size if dest.exists() else 0
        if expected_size and have >= expected_size:
            print(f"  already complete: {have} bytes")
            return
        if have == last_size:
            attempt += 1
        else:
            attempt = 0   # we made forward progress since the last failure - reset the retry budget
        if attempt >= max_retries:
            raise SystemExit(f"Gave up after {max_retries} retries with no progress past {have} bytes. "
                              f"Re-run the same command later to resume from here.")
        last_size = have

        headers = {"User-Agent": "CodeGuardian-AI/data-prep"}
        if have:
            headers["Range"] = f"bytes={have}-"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                mode = "ab" if have else "wb"
                with open(dest, mode) as f:
                    while True:
                        data = resp.read(chunk)
                        if not data:
                            break
                        f.write(data)
                        now = dest.stat().st_size
                        if now // (100 << 20) != have // (100 << 20):   # log every ~100MB
                            elapsed = max(time.time() - t_start, 0.01)
                            rate = (now - bytes_at_start) / elapsed / (1 << 20)
                            pct = f"{100 * now / expected_size:.1f}%" if expected_size else "?"
                            print(f"  {now / (1<<30):.2f} GB downloaded ({pct}, ~{rate:.2f} MB/s avg)")
                        have = now
            if expected_size is None or have >= expected_size:
                print(f"  done: {have} bytes")
                return
        except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
            print(f"  network error at {have} bytes ({e}); retrying in 10s ...")
            time.sleep(10)


# ------------------------------------------------------------- extract + build sqlite db

def extract_sql_gz(zip_path: Path) -> Path:
    if SQL_GZ_PATH.exists():
        print(f"  [skip] {SQL_GZ_PATH.name} already extracted")
        return SQL_GZ_PATH
    print(f"Extracting {SQL_GZ_MEMBER} from {zip_path.name} ...")
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open(SQL_GZ_MEMBER) as src, open(SQL_GZ_PATH, "wb") as dst:
            shutil.copyfileobj(src, dst, length=1 << 20)
    print(f"  wrote {SQL_GZ_PATH} ({SQL_GZ_PATH.stat().st_size // (1<<20)} MB)")
    return SQL_GZ_PATH


def build_sqlite_db(sql_gz_path: Path, db_path: Path) -> Path:
    if db_path.exists():
        print(f"  [skip] {db_path.name} already built")
        return db_path
    if shutil.which("sqlite3") is None:
        raise SystemExit(
            "The 'sqlite3' command-line tool is not on PATH (it ships with macOS/most Linux "
            "distros; on Windows install it from https://sqlite.org/download.html). Manual "
            f"fallback: gunzip {sql_gz_path} and run `sqlite3 {db_path} < CVEfixes.sql` yourself, "
            "then re-run this script with --db-path pointing at the resulting file."
        )
    print(f"Decompressing {sql_gz_path.name} (this is the largest single step - tens of GB of SQL text) ...")
    with gzip.open(sql_gz_path, "rb") as fin, open(SQL_PATH, "wb") as fout:
        shutil.copyfileobj(fin, fout, length=1 << 20)
    print(f"  wrote {SQL_PATH} ({SQL_PATH.stat().st_size // (1<<30)} GB)")

    print(f"Loading into SQLite ({db_path}) via the sqlite3 CLI ...")
    with open(SQL_PATH, "rb") as fin:
        subprocess.run(["sqlite3", str(db_path)], stdin=fin, check=True)
    print(f"  built {db_path} ({db_path.stat().st_size // (1<<30)} GB)")
    return db_path


# ------------------------------------------------------------- query + feature-ready rows

QUERY = """
SELECT
    m.method_change_id, m.name AS method_name, m.code, m.before_change,
    f.file_change_id, f.hash, f.filename, f.programming_language,
    f.code_before, f.code_after,
    c.author_date,
    r.repo_name,
    fx.cve_id
FROM method_change m
JOIN file_change f ON m.file_change_id = f.file_change_id
JOIN commits c ON f.hash = c.hash
JOIN fixes fx ON c.hash = fx.hash
LEFT JOIN repository r ON c.repo_url = r.repo_url
WHERE f.programming_language = ?
"""

CWE_QUERY = "SELECT cve_id, cwe_id FROM cwe_classification"


def _normalized_hash(text: str) -> str:
    return hashlib.sha256(_WS_RE.sub(" ", text).strip().encode("utf-8", "replace")).hexdigest()


def _function_name(fn_node, source: bytes) -> str:
    """Name extraction that works across grammars (mirrors
    core.languages.generic_hotspots's own cross-grammar name logic)."""
    nn = fn_node.child_by_field_name("name")
    if nn is not None:
        return node_text(nn, source)
    if fn_node.parent is not None and fn_node.parent.type == "variable_declarator":
        vn = fn_node.parent.child_by_field_name("name")
        if vn is not None:
            return node_text(vn, source)
    return ""


def _extra_negative_functions(code_after: str, filename: str, already_named: set[str]) -> list[str]:
    """Functions in the file's post-fix version that method_change never
    touched - parsed with this app's OWN tree-sitter language packs (the
    same function-boundary definition used everywhere else: `pack.functions`
    node types), not a regex. Capped per file so one huge file can't flood
    the dataset with easy negatives."""
    if not code_after:
        return []
    pack = detect_language(filename)
    try:
        parsed = pack.parse(code_after)
    except Exception:
        return []
    source = parsed.source
    out = []
    for n, _ in walk(parsed.tree.root_node):
        if n.type not in pack.functions:
            continue
        name = _function_name(n, source)
        if name in already_named:
            continue
        text = node_text(n, source)
        if MIN_CHARS <= len(text) <= MAX_CHARS:
            out.append(text)
        if len(out) >= MAX_EXTRA_NEG_PER_FILE:
            break
    return out


def extract_language(db_path: Path, lang_key: str) -> pd.DataFrame:
    db_lang = LANG_MAP[lang_key]
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    print(f"\nQuerying method_change rows for {db_lang} ...")
    cwe_by_cve: dict[str, str] = {}
    for row in conn.execute(CWE_QUERY):
        cwe_by_cve.setdefault(row["cve_id"], row["cwe_id"])

    rows = conn.execute(QUERY, (db_lang,)).fetchall()
    print(f"  {len(rows)} method_change rows")

    by_file: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        by_file.setdefault(row["file_change_id"], []).append(row)

    records = []
    for file_change_id, file_rows in by_file.items():
        first = file_rows[0]
        project = first["repo_name"] or (first["hash"] or "")[:12]
        cwe = cwe_by_cve.get(first["cve_id"])
        named = {r["method_name"] for r in file_rows}

        for r in file_rows:
            code = r["code"] or ""
            if not (MIN_CHARS <= len(code) <= MAX_CHARS):
                continue
            records.append({
                "func": code,
                "label": 1 if r["before_change"] else 0,
                "project": project,
                "cve_id": r["cve_id"],
                "cwe": cwe,
                "commit_hash": r["hash"],
                "author_date": r["author_date"],
                "source": "before_after_twin",
            })

        for extra in _extra_negative_functions(first["code_after"], first["filename"], named):
            records.append({
                "func": extra,
                "label": 0,
                "project": project,
                "cve_id": first["cve_id"],
                "cwe": cwe,
                "commit_hash": first["hash"],
                "author_date": first["author_date"],
                "source": "unchanged_in_file",
            })

    conn.close()
    df = pd.DataFrame.from_records(records)
    if df.empty:
        print(f"  no usable rows for {db_lang}")
        return df

    df["_dedup_hash"] = df["func"].apply(_normalized_hash)
    before = len(df)
    df = df.drop_duplicates(subset="_dedup_hash").drop(columns="_dedup_hash").reset_index(drop=True)
    print(f"  dropped {before - len(df)} exact/whitespace-duplicate functions -> {len(df)} rows")
    print(f"  label=1 (vulnerable): {int((df['label'] == 1).sum())}  "
          f"label=0 (clean): {int((df['label'] == 0).sum())}  "
          f"projects: {df['project'].nunique()}")
    return df


# ------------------------------------------------------------- orchestration

def prepare(db_path: str | None = None, keep_raw: bool = False, download_only: bool = False) -> dict:
    if download_only:
        print(f"Downloading {ZIP_URL} -> {ZIP_PATH}")
        download_with_resume(ZIP_URL, ZIP_PATH, expected_size=ZIP_SIZE)
        return {}

    if db_path:
        db = Path(db_path)
        if not db.exists():
            raise SystemExit(f"{db} not found.")
    else:
        print(f"Downloading {ZIP_URL} -> {ZIP_PATH}")
        download_with_resume(ZIP_URL, ZIP_PATH, expected_size=ZIP_SIZE)
        sql_gz = extract_sql_gz(ZIP_PATH)
        db = build_sqlite_db(sql_gz, DB_PATH)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    counts = {}
    for lang_key in ("python", "javascript"):
        df = extract_language(db, lang_key)
        out_path = PROCESSED_DIR / f"cvefixes_{lang_key}.parquet"
        df.to_parquet(out_path, index=False)
        print(f"Wrote {out_path} ({len(df)} rows)")
        counts[lang_key] = {"total": len(df), "vulnerable": int((df["label"] == 1).sum()) if len(df) else 0}

    if not keep_raw and not db_path:
        print("\nDeleting raw data (zip, extracted .sql, rebuilt .db) - "
              "only the compact Parquet files above are kept.")
        for p in (ZIP_PATH, SQL_GZ_PATH, SQL_PATH, DB_PATH):
            if p.exists():
                p.unlink()
        if RAW_DIR.exists() and not any(RAW_DIR.iterdir()):
            RAW_DIR.rmdir()

    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--download-only", action="store_true", help="Just (resumably) fetch the zip and stop.")
    ap.add_argument("--db-path", default=None, help="Use an already-built CVEfixes.db instead of downloading.")
    ap.add_argument("--keep-raw", action="store_true", help="Skip deleting the zip/.sql/.db afterwards (debugging).")
    args = ap.parse_args()
    result = prepare(db_path=args.db_path, keep_raw=args.keep_raw, download_only=args.download_only)
    if result:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
