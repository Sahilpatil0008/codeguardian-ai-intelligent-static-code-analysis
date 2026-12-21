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
ZIP_MD5 = "4586a358977acfa4c60b1a2cdd096221"   # per https://zenodo.org/api/records/13118970 - verified after download, not trusted blindly either
ZIP_PATH = RAW_DIR / ZIP_NAME
SQL_GZ_MEMBER = "CVEfixes_v1.0.8/Data/CVEfixes_v1.0.8.sql.gz"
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
        if expected_size and have == expected_size:
            print(f"  already complete: {have} bytes")
            return
        if expected_size and have > expected_size:
            # overshoot past the known-correct size means the file is
            # corrupt (e.g. two concurrent runs both appending to the same
            # path at once, or a Range request the server didn't honour) -
            # there's no way to know WHERE the extra bytes are, so the only
            # safe fix is to discard this file and redownload from zero.
            print(f"  {dest.name} is {have - expected_size} bytes LARGER than the known-correct "
                  f"size ({expected_size}) - treating as corrupt, deleting, and restarting the "
                  f"download from scratch (resuming a corrupt file can't be done safely).")
            dest.unlink()
            have = 0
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
            if expected_size is None or have == expected_size:
                print(f"  done: {have} bytes")
                return
        except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
            print(f"  network error at {have} bytes ({e}); retrying in 10s ...")
            time.sleep(10)


def verify_checksum(path: Path, expected_md5: str) -> None:
    """Hashes the whole file and compares to the Zenodo-published MD5.
    Size matching alone isn't enough - two concurrent writers to the same
    path can produce a file that happens to land on the right final size
    while still containing corrupted/interleaved bytes in the middle."""
    print(f"Verifying {path.name} against published MD5 {expected_md5} ...")
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    got = h.hexdigest()
    if got != expected_md5:
        path.unlink()
        raise SystemExit(f"{path.name} MD5 mismatch (got {got}, expected {expected_md5}) - "
                          f"deleted the corrupt file. Re-run this command to redownload from scratch.")
    print("  checksum OK")


# ------------------------------------------------------------- extract + build sqlite db

def extract_sql_gz(zip_path: Path) -> Path:
    if SQL_GZ_PATH.exists():
        print(f"  [skip] {SQL_GZ_PATH.name} already extracted")
        return SQL_GZ_PATH
    with zipfile.ZipFile(zip_path) as zf:
        member = SQL_GZ_MEMBER
        if member not in zf.namelist():
            # the exact in-archive path has moved between CVEfixes releases
            # before (it did between when this was written and v1.0.8's real
            # layout) - fall back to finding the one *.sql.gz member rather
            # than hardcoding a path that can silently go stale again.
            candidates = [n for n in zf.namelist() if n.endswith(".sql.gz")]
            if len(candidates) != 1:
                raise SystemExit(f"Expected exactly one *.sql.gz member in {zip_path.name}, "
                                  f"found {candidates!r}. Update SQL_GZ_MEMBER.")
            member = candidates[0]
        print(f"Extracting {member} from {zip_path.name} ...")
        with zf.open(member) as src, open(SQL_GZ_PATH, "wb") as dst:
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
    f.code_after,
    c.author_date,
    r.repo_name,
    fx.cve_id
FROM method_change m
JOIN file_change f ON m.file_change_id = f.file_change_id
JOIN commits c ON f.hash = c.hash
JOIN fixes fx ON c.hash = fx.hash
LEFT JOIN repository r ON c.repo_url = r.repo_url
WHERE f.programming_language = ?
  AND (f.code_after IS NULL OR LENGTH(f.code_after) <= 500000)
ORDER BY f.file_change_id
"""
# ORDER BY f.file_change_id lets extract_language group rows by scanning the
# cursor ONCE, processing (and discarding) each file_change_id's rows as
# soon as the next different id appears, instead of first collecting every
# row for the whole language into one big dict-of-lists before processing
# anything. For JavaScript's ~45k post-cap rows (vs Python's ~9k) that
# dict-of-lists held every row - and every row's code_after text - in
# memory simultaneously, which is the leading suspect for two silent,
# traceback-free process deaths at this exact step (consistent with an
# OOM/jetsam kill, not a catchable Python exception).
# code_before is deliberately NOT selected - nothing in this module reads it,
# and for JavaScript's ~175k method_change rows (vs Python's ~9k) pulling an
# unused full-file-text column into memory for every row was a real
# contributor to a memory-pressure kill observed during this dataset's first
# extraction attempt. The code_after size cap above guards the other half:
# one bundled/minified file's full text multiplied across every method
# matched in it.

CWE_QUERY = "SELECT cve_id, cwe_id FROM cwe_classification"


def _before_change(val) -> bool:
    """Robustly coerce method_change.before_change to a real bool.

    SQLite has no native boolean type - a value stored (or re-created via
    this script's own sqlite3-CLI import of the SQL dump) with TEXT affinity
    comes back from sqlite3's Python adapter as the STRING "0" or "1" (or
    "False"/"True"), not an int - and `1 if "0" else 0` is a classic
    truthiness bug: a non-empty string is always truthy, so EVERY row would
    get label=1 regardless of its real value. This was caught only after a
    real training run showed 100% of before_after_twin rows labelled
    vulnerable and 0% labelled clean, which is not a plausible real
    distribution - it was this exact bug."""
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "t", "yes")
    return bool(val)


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


MAX_FILE_CHARS_FOR_EXTRA_NEG = 300_000   # ~300KB - CVEfixes' JavaScript file_change.code_after
                                          # includes real-world minified/bundled files far bigger
                                          # than any hand-written source file; tree-sitter parsing
                                          # one of those is slow and (worse) a native crash risk
                                          # that bypasses the `except Exception` below entirely -
                                          # skip those files rather than risk killing the whole run.


def _extra_negative_functions(code_after: str, filename: str, already_named: set[str]) -> list[str]:
    """Functions in the file's post-fix version that method_change never
    touched - parsed with this app's OWN tree-sitter language packs (the
    same function-boundary definition used everywhere else: `pack.functions`
    node types), not a regex. Capped per file so one huge file can't flood
    the dataset with easy negatives."""
    if not code_after or len(code_after) > MAX_FILE_CHARS_FOR_EXTRA_NEG:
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

    def _process_group(file_change_id, file_rows: list[sqlite3.Row], records: list, cwe_by_cve: dict) -> None:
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
                "label": 1 if _before_change(r["before_change"]) else 0,
                "project": project,
                "cve_id": r["cve_id"],
                "cwe": cwe,
                "commit_hash": r["hash"],
                "author_date": r["author_date"],
                "source": "before_after_twin",
                # pairing key for paired-accuracy eval: same file_change_id +
                # method_name links a before_change=1 row to its own after
                # twin (before_change=0, same name, same file change)
                "file_change_id": file_change_id,
                "method_name": r["method_name"],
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
                "file_change_id": file_change_id,
                "method_name": None,
            })

    # Single pass over the cursor, relying on the SQL-level ORDER BY
    # f.file_change_id: process (and let Python GC) each file_change_id's
    # rows as soon as the next different id is seen, instead of first
    # collecting every row for the whole language into one big
    # dict-of-lists (by_file) before processing anything. That two-pass
    # version held every row - and every row's code_after text - in memory
    # simultaneously; for JavaScript's ~45k post-cap rows (vs Python's ~9k)
    # that is the leading suspect for two silent, traceback-free process
    # deaths at this exact step (consistent with an OOM/jetsam kill, not a
    # catchable Python exception - nothing to `except` against).
    records: list[dict] = []
    skipped_groups = 0
    n_rows = 0
    n_groups = 0
    current_id = None
    current_rows: list[sqlite3.Row] = []
    for row in conn.execute(QUERY, (db_lang,)):
        n_rows += 1
        fcid = row["file_change_id"]
        if current_id is not None and fcid != current_id:
            n_groups += 1
            try:
                _process_group(current_id, current_rows, records, cwe_by_cve)
            except Exception:
                # one pathological file_change group (malformed row, a
                # tree-sitter edge case _extra_negative_functions's own
                # try/except didn't anticipate, etc.) must never take down
                # the whole language's extraction - same per-item isolation
                # philosophy as the rest of this codebase (e.g.
                # github_scan.py's per-file error isolation).
                skipped_groups += 1
            current_rows = []
            if n_groups % 5000 == 0:
                print(f"  ... {n_groups} file groups processed ({n_rows} rows seen, "
                      f"{len(records)} records so far)", flush=True)
        current_id = fcid
        current_rows.append(row)
    if current_rows:
        n_groups += 1
        try:
            _process_group(current_id, current_rows, records, cwe_by_cve)
        except Exception:
            skipped_groups += 1

    print(f"  {n_rows} method_change rows, {n_groups} distinct file_change groups", flush=True)
    if skipped_groups:
        print(f"  skipped {skipped_groups} file_change group(s) due to per-group errors", flush=True)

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
        verify_checksum(ZIP_PATH, ZIP_MD5)
        return {}

    if db_path:
        db = Path(db_path)
        if not db.exists():
            raise SystemExit(f"{db} not found.")
    else:
        print(f"Downloading {ZIP_URL} -> {ZIP_PATH}")
        download_with_resume(ZIP_URL, ZIP_PATH, expected_size=ZIP_SIZE)
        verify_checksum(ZIP_PATH, ZIP_MD5)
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
