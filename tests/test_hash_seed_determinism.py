"""Batch results must not depend on Python's string hash salt.

Python salts `hash()` for `str` once per process, so iterating over a set or a
dict keyed by such hashes can run in a different order from one process to the
next. Tests in a single process cannot see that, so this one runs the same
fixed-seed batches in two processes with different `PYTHONHASHSEED` values and
compares what they write. Wall-clock columns (`seconds` in the name) are left out.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

BATCHES = {
    "simulate": (["simulate", "--games", "3", "--seed", "7", "--crew", "greedy", "--no-replays", "--no-measure"], "games.csv"),
    "campaign-sim": (["campaign-sim", "--campaigns", "1", "--seed", "3"], "campaigns.csv"),
}


def _run(args: list[str], out: Path, hash_seed: str) -> None:
    env = {**os.environ, "PYTHONHASHSEED": hash_seed}
    code = "import sys; from cold_orbit.cli import main; sys.exit(main(sys.argv[1:]))"
    subprocess.run([sys.executable, "-c", code, *args, "--out", str(out)], env=env, check=True, capture_output=True)


def _untimed(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _untimed(v) for k, v in value.items() if "seconds" not in k}
    if isinstance(value, list):
        return [_untimed(v) for v in value]
    return value


def _results(run: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in sorted(run.iterdir()):
        if f.suffix == ".csv":
            with f.open(encoding="utf-8", newline="") as fh:
                out[f.name] = _untimed(list(csv.DictReader(fh)))
        elif f.name == "summary.json":
            out[f.name] = _untimed(json.loads(f.read_text(encoding="utf-8")))
    return out


@pytest.mark.parametrize("batch", sorted(BATCHES))
def test_batch_results_do_not_depend_on_the_hash_seed(batch: str, tmp_path: Path) -> None:
    args, must_have = BATCHES[batch]
    _run(args, tmp_path / "a", "0")
    _run(args, tmp_path / "b", "1")
    a, b = _results(tmp_path / "a"), _results(tmp_path / "b")
    assert a[must_have], f"{batch} wrote no rows to {must_have}"
    for name in a:
        assert a[name] == b[name], f"{batch}: {name} differs between PYTHONHASHSEED=0 and 1"
