"""Downloads the public datasets and stores small offline snapshots in ``data/``.

Usage: python scripts/prepare_datasets.py
"""

from __future__ import annotations

import ast
import gzip
import hashlib
import json
import warnings
from collections.abc import Iterable

from datasets import load_dataset

from rltest.config import Settings
from rltest.data.extraction import FunctionExtractor
from rltest.sandbox.container import image_name

warnings.filterwarnings("ignore")


def write_jsonl(name: str, rows: list[dict]) -> None:
    path = Settings().data_dir / name
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", encoding="utf-8", newline="\n") as stream:
        stream.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    print(f"{name}: {len(rows)} problems")


def humaneval_rows() -> list[dict]:
    return [
        {
            "task_id": row["task_id"],
            "source": row["prompt"] + row["canonical_solution"],
            "entry_point": row["entry_point"],
            "test_code": row["test"],
        }
        for row in load_dataset("openai/openai_humaneval", split="test")
    ]


def digest(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()


def extract_rows(records: Iterable[dict], seen: set[str], skipped_files: set) -> list[dict]:
    """Extract unique functions, ignoring files that belong to the training set."""
    rows = []
    for record in records:
        if (record["repo"], record["code_file"]) in skipped_files:
            continue
        try:
            functions = FunctionExtractor(record["code_src"]).extract()
        except (SyntaxError, RecursionError):
            continue
        for name, source in functions:
            function = next(
                ast.unparse(n)
                for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name == name
            )
            if digest(function) in seen:
                continue
            seen.add(digest(function))
            rows.append(
                {
                    "task_id": f"{record['repo']}/{record['code_file']}::{name}",
                    "source": source,
                    "entry_point": name,
                }
            )
    return rows


def container_rows(records: Iterable[dict]) -> list[dict]:
    """Complete repository files; they run in the Docker image of their project."""
    return [
        {
            "task_id": record["id"],
            "source": record["code_src"],
            "container": {
                "image": image_name(record["repo"], record["version"], record["instance_id"]),
                "commit": record["base_commit"],
                "code_file": record["code_file"],
            },
        }
        for record in records
    ]


def main() -> None:
    write_jsonl("humaneval.jsonl", humaneval_rows())
    lite = load_dataset("kjain14/testgenevallite", split="test")
    full = load_dataset("kjain14/testgeneval", split="test")
    write_jsonl("testgenevallite_docker.jsonl.gz", container_rows(lite))
    write_jsonl("testgeneval_docker.jsonl.gz", container_rows(full))
    seen: set[str] = set()
    write_jsonl("testgenevallite.jsonl", extract_rows(lite, seen, set()))
    # TestGenEvalLite is a subset of TestGenEval: shared files and functions are
    # removed from the main experiment to avoid data leakage.
    lite_files = {(row["repo"], row["code_file"]) for row in lite}
    write_jsonl("testgeneval.jsonl", extract_rows(full, seen, lite_files))


if __name__ == "__main__":
    main()
