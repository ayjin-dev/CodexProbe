"""Display final model output or pretty-print complete recorded payloads."""

import argparse
import base64
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--view", choices=["output", "request", "full"], default="output")
    args = parser.parse_args()
    for line in args.log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        print(f"\n=== Call {record.get('sequence', '?')} ===")
        if args.view != "output":
            value = record if args.view == "full" else record.get("request")
            print(json.dumps(value, ensure_ascii=False, indent=2))
            continue
        response = record.get("response") or {}
        sse = response.get("sse") or {}
        final = sse.get("final_response")
        if final is None and not sse:
            raw = base64.b64decode(response.get("body_base64", ""))
            try:
                final = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                print(raw.decode("utf-8", errors="replace"))
                continue
        if not isinstance(final, dict):
            print("No final response snapshot. Use --view full to inspect events/errors.")
            continue
        for item in final.get("output", []):
            if item.get("type") == "message":
                for content in item.get("content", []):
                    if content.get("type") == "output_text":
                        print(content.get("text", ""))
            else:
                print(json.dumps(item, ensure_ascii=False, indent=2))
        for choice in final.get("choices", []):
            print(json.dumps(choice.get("message", {}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
