"""Create a fresh broken fixture without overwriting previous experiment files."""

import shutil
from uuid import uuid4
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def main():
    examples = Path(__file__).resolve().parent
    runs = examples / "runs"
    runs.mkdir(exist_ok=True)
    # These are workspace fixtures, not private temporary directories.
    # mkdtemp's 0700 creates a restricted Windows DACL that excludes the
    # separate Codex sandbox account. Normal mkdir inherits workspace access.
    destination = runs / ("qwen_task_" + uuid4().hex[:12])
    destination.mkdir()
    for name in ("TASK.md", "test_calculator.py"):
        shutil.copyfile(examples / "coding_task" / name, destination / name)
    (destination / "calculator.py").write_text(
        '"""Deliberately broken fixture for a fresh recording."""\n\n'
        'def mean(values):\n'
        '    if not values:\n'
        '        raise ValueError("values must not be empty")\n'
        '    return sum(values) / (len(values) + 1)\n', encoding="utf-8")
    print(destination)
    baseline = subprocess.run([sys.executable, "-m", "unittest", "-v"],
                              cwd=destination, capture_output=True, text=True, timeout=30)
    report = {"returncode": baseline.returncode,
              "stdout": baseline.stdout, "stderr": baseline.stderr,
              "test_sha256": hashlib.sha256((destination / "test_calculator.py").read_bytes()).hexdigest()}
    (destination / "baseline.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(baseline.stdout + baseline.stderr)
    if baseline.returncode != 1 or "failures=3" not in baseline.stderr:
        raise RuntimeError("Unexpected baseline; inspect baseline.json before using this task")
    print("Baseline confirmed: 3 failures, 1 pass; saved baseline.json and test hash.")


if __name__ == "__main__":
    main()
