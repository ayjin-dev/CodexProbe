"""Run the unchanged recorder against a JSON-configured backend."""

import argparse
import json
import time
from pathlib import Path

from codex_probe import ProxyRecorder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    recorder = ProxyRecorder(json.loads(args.config.read_text(encoding="utf-8")))
    print(f"Proxy ready: {recorder.start()}", flush=True)
    print(f"Upstream: {recorder.config.backend_url}", flush=True)
    print(f"Log: {recorder.log_path.resolve()}", flush=True)
    try:
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        print(f"Recorded calls: {len(recorder.stop())}", flush=True)


if __name__ == "__main__":
    main()
