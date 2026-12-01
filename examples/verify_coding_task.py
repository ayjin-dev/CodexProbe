"""Independently check test-file integrity and rerun a prepared task's tests."""

import argparse
import hashlib
import json
import subprocess
import sys

from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    args = parser.parse_args()
    baseline = json.loads((args.task / "baseline.json").read_text(encoding="utf-8"))
    actual = hashlib.sha256((args.task / "test_calculator.py").read_bytes()).hexdigest()
    intact = actual == baseline["test_sha256"]
    result = subprocess.run([sys.executable, "-m", "unittest", "-v"], cwd=args.task,
                            capture_output=True, text=True, timeout=30)
    print(result.stdout + result.stderr)
    verified = (intact and result.returncode == 0
                and "Ran 4 tests" in result.stderr and baseline["returncode"] == 1)
    print(json.dumps({"test_file_unchanged": intact, "baseline_exit_code": baseline["returncode"],
                      "current_exit_code": result.returncode, "verified_fix": verified}, indent=2))
    return 0 if verified else 1


if __name__ == "__main__":
    sys.exit(main())
