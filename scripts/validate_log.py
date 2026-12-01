"""Validate one or more completed recorder JSONL sessions without network calls."""
import argparse
import json
from pathlib import Path

from codex_probe.log_validation import validate_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+")
    args = parser.parse_args()
    success = True
    for path in args.logs:
        try:
            report = validate_file(path)
        except OSError as exc:
            report = {"valid": False, "errors": [str(exc)]}
        print(json.dumps({"file": str(path), **report}, ensure_ascii=False, indent=2))
        success = success and report["valid"]
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
