"""Print timings only, without model inputs, outputs or credentials."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.log.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    for row in sorted(rows, key=lambda r: r["sequence"]):
        result = {"call": row["sequence"], "path": row["request"]["path"],
                  "status": (row.get("response") or {}).get("status_code"),
                  "error": row.get("error")}
        for field in ["headers_ms", "first_byte_ms", "first_delta_ms", "terminal_event_ms", "total_ms"]:
            value = row.get(field)
            result[field.replace("_ms", "_s")] = round(value / 1000, 3) if value is not None else None
        terminal = row.get("terminal_event_ms")
        total = row.get("total_ms")
        result["after_terminal_s"] = (round((total - terminal) / 1000, 3)
                                      if terminal is not None and total is not None else None)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
