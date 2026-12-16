"""
CodeGuardian AI - DiverseVul dataset download + prep (C/C++ vulnerability
function pairs, real-world data for the C model).

Source: https://huggingface.co/datasets/bstee615/diversevul (an unofficial
public mirror of the DiverseVul dataset - Chen et al., RAID 2023,
https://github.com/wagner-group/diversevul). The authors' own repo has no
explicit LICENSE file; this is a research dataset used here for non-commercial
academic/educational purposes consistent with its stated research intent.
That ambiguity is documented honestly rather than claimed as a clean licence.

DiverseVul has NO language column - it spans C, C++ and a handful of other
languages across ~800 real open-source projects (linux, openssl, FFmpeg,
qemu, ...). We keep only rows that actually parse as C: using the same
tree-sitter-c grammar the rest of this app uses, a row is kept if it contains
at least one `function_definition` node and under 5% ERROR/MISSING nodes.
This is an honest, content-based filter, not a filename/extension check
(the dataset has no filenames) - it will also keep some C-compatible C++
functions and drop some genuine C functions whose signature got truncated
by the extraction tool upstream (e.g. a return type left on a prior line).

CVEfixes (the spec's primary source for Python/JavaScript) is NOT used here:
its only distribution is a single 12.7GB Zenodo archive (full SQL dump of
every changed file, not just functions), which conflicts with "runs on a
laptop". See docs/ML.md for the full explanation - Python/JS keep the
existing synthetic-data model, labelled as such everywhere.

Usage:
  python -m app.ml.data.prepare_diversevul                  # download + prep
  python -m app.ml.data.prepare_diversevul --local-dir DIR   # use already-downloaded parquet files
  python -m app.ml.data.prepare_diversevul --cap 20000       # cap final row count (default below)
"""
from __future__ import annotations

import argparse
import hashlib
import re
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd
import tree_sitter_c as tsc
from tree_sitter import Language, Parser

RAW_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "raw" / "diversevul"
PROCESSED_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "processed"
OUT_PATH = PROCESSED_DIR / "diversevul_c.parquet"

# HF's own "auto-converted parquet" API - public, no auth, resolved via the
# dataset's /parquet endpoint (https://huggingface.co/api/datasets/<repo>/parquet).
HF_FILES = {
    "train-0.parquet": "https://huggingface.co/api/datasets/bstee615/diversevul/parquet/default/train/0.parquet",
    "train-1.parquet": "https://huggingface.co/api/datasets/bstee615/diversevul/parquet/default/train/1.parquet",
    "validation-0.parquet": "https://huggingface.co/api/datasets/bstee615/diversevul/parquet/default/validation/0.parquet",
    "test-0.parquet": "https://huggingface.co/api/datasets/bstee615/diversevul/parquet/default/test/0.parquet",
}

DEFAULT_CAP = 20_000
MIN_CHARS = 20
MAX_CHARS = 20_000
MAX_ERROR_RATIO = 0.05

_C_LANGUAGE = Language(tsc.language())
_WS_RE = re.compile(r"\s+")


def _download(name: str, url: str, dest: Path) -> None:
    if dest.exists():
        print(f"  [skip] {name} already downloaded ({dest.stat().st_size // 1024} KB)")
        return
    print(f"  downloading {name} ...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CodeGuardian-AI/data-prep"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except (urllib.error.URLError, urllib.error.HTTPError) as e:
        raise SystemExit(
            f"Could not download {name} from {url}: {e}\n"
            f"Manual fallback: download the DiverseVul parquet files yourself from "
            f"https://huggingface.co/datasets/bstee615/diversevul/tree/main "
            f"(or the dataset viewer's 'Auto-converted Parquet' files) into a local "
            f"directory, then re-run with --local-dir <that directory>."
        )
    print(f"  saved {name} ({dest.stat().st_size // 1024} KB)")


def _ensure_downloaded() -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in HF_FILES.items():
        _download(name, url, RAW_DIR / name)
    return RAW_DIR


def _is_c_like(func_text: str) -> bool:
    """Content-based C filter (no filenames in this dataset): parses with the
    SAME tree-sitter-c grammar the app's own C language pack uses, requires at
    least one function_definition node, and caps the ERROR/MISSING node ratio."""
    parser = Parser(_C_LANGUAGE)
    tree = parser.parse(func_text.encode("utf-8", errors="replace"))
    total = errors = 0
    has_func = False
    stack = [tree.root_node]
    while stack:
        n = stack.pop()
        total += 1
        if n.type == "ERROR" or n.is_missing:
            errors += 1
        if n.type == "function_definition":
            has_func = True
        stack.extend(n.children)
    return has_func and (errors / max(total, 1)) < MAX_ERROR_RATIO


def _normalized_hash(text: str) -> str:
    return hashlib.sha256(_WS_RE.sub(" ", text).strip().encode("utf-8", "replace")).hexdigest()


def prepare(local_dir: str | None, cap: int, seed: int = 42) -> pd.DataFrame:
    src_dir = Path(local_dir) if local_dir else _ensure_downloaded()
    files = sorted(src_dir.glob("*.parquet"))
    if not files:
        raise SystemExit(f"No .parquet files found in {src_dir}. "
                         f"Expected the DiverseVul train/validation/test parquet files.")

    print(f"\nLoading {len(files)} parquet file(s) from {src_dir} ...")
    frames = [pd.read_parquet(f) for f in files]
    df = pd.concat(frames, ignore_index=True)
    print(f"  total rows across all splits: {len(df)}")

    print("Filtering to C-parseable functions (tree-sitter-c, <5% error nodes) ...")
    df = df[df["func"].apply(_is_c_like)]
    print(f"  kept {len(df)} rows after C-parse filter")

    lengths = df["func"].str.len()
    df = df[(lengths >= MIN_CHARS) & (lengths <= MAX_CHARS)]
    print(f"  kept {len(df)} rows after length filter ({MIN_CHARS}-{MAX_CHARS} chars)")

    df["_dedup_hash"] = df["func"].apply(_normalized_hash)
    before = len(df)
    df = df.drop_duplicates(subset="_dedup_hash")
    print(f"  dropped {before - len(df)} exact/whitespace-duplicate functions -> {len(df)} rows")

    # Project-level cap: never split a project across the cap boundary -
    # shuffle whole projects in, stop once we reach the target row count.
    # This also keeps the split step (train_c.py) free to group by project
    # without the cap itself having silently pre-leaked a partial project.
    projects = df["project"].drop_duplicates().sample(frac=1.0, random_state=seed).tolist()
    kept_projects: list[str] = []
    running = 0
    for p in projects:
        if running >= cap:
            break
        kept_projects.append(p)
        running += int((df["project"] == p).sum())
    df = df[df["project"].isin(kept_projects)]

    df = df.rename(columns={"target": "label"})[["func", "label", "project", "commit_id", "cwe"]]
    df = df.reset_index(drop=True)

    print(f"\nFinal dataset: {len(df)} functions from {df['project'].nunique()} projects "
          f"(cap={cap})")
    print(f"  label=1 (vulnerable): {int((df['label'] == 1).sum())}")
    print(f"  label=0 (clean):      {int((df['label'] == 0).sum())}")
    print(f"  imbalance ratio clean:vulnerable = "
          f"{(df['label'] == 0).sum() / max((df['label'] == 1).sum(), 1):.1f} : 1")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT_PATH, index=False)
    print(f"\nWrote {OUT_PATH}")
    return df


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--local-dir", default=None,
                    help="Use already-downloaded parquet files from this directory instead of downloading.")
    ap.add_argument("--cap", type=int, default=DEFAULT_CAP,
                    help=f"Max rows to keep after filtering/dedup, sampled whole-project at a time "
                         f"(default {DEFAULT_CAP} - chosen so feature extraction + training finishes "
                         f"in a few minutes on a laptop CPU).")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    prepare(args.local_dir, args.cap, args.seed)


if __name__ == "__main__":
    main()
