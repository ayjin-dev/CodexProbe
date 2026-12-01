"""Run a local recorder for Codex's existing ChatGPT login.

No login files are read by this script. Codex supplies authentication headers.
"""

import time

from codex_probe import ProxyRecorder


def main():
    recorder = ProxyRecorder({
        "backend_url": "https://chatgpt.com/backend-api/codex",
        "backend_name": "chatgpt-account",
        "listen_port": 8135,
        "read_timeout_s": 300,
        # Honor HTTP(S)_PROXY / certificate environment settings when present.
        "trust_env": True,
        "log_dir": "locallogs",
    })
    endpoint = recorder.start()
    print(f"Proxy ready: {endpoint}", flush=True)
    print("Upstream: https://chatgpt.com/backend-api/codex", flush=True)
    print(f"Log: {recorder.log_path.resolve()}", flush=True)
    print("Keep running; execute the README step-4 command in Terminal B.", flush=True)
    print("Press Ctrl+C AFTER Codex finishes to flush and close the session.", flush=True)
    try:
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        calls = recorder.stop()
        print(f"Recorded calls: {len(calls)}", flush=True)


if __name__ == "__main__":
    main()
