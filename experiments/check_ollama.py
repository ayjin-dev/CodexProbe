"""Check a local Ollama model; optionally probe both wire formats via recorder.

Run from the project root. No cloud fallback, installation, or model download.
"""

import argparse
import json
import sys

import httpx

from codex_probe import ProxyRecorder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5-coder:7b")
    parser.add_argument("--probe", action="store_true",
                        help="Generate a short response on each API through the recorder")
    args = parser.parse_args()
    origin = "http://127.0.0.1:11434"
    try:
        with httpx.Client(trust_env=False, timeout=15) as client:
            version = client.get(origin + "/api/version")
            version.raise_for_status()
            print("Ollama:", version.json().get("version"))
            tags = client.get(origin + "/api/tags")
            tags.raise_for_status()
            names = [model["name"] for model in tags.json().get("models", [])]
            if args.model not in names:
                print(f"Model missing. Run: ollama pull {args.model}")
                return 2
            shown = client.post(origin + "/api/show", json={"model": args.model})
            shown.raise_for_status()
            print("Model:", args.model)
            print("Capabilities:", shown.json().get("capabilities", "not reported"))
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Local Ollama check failed: {type(exc).__name__}: {exc}")
        print("Install/start Ollama first. No OpenAI request was attempted.")
        return 1
    if not args.probe:
        return 0
    recorder = ProxyRecorder({"backend_url": origin + "/v1",
                              "backend_name": "local-ollama-qwen-preflight",
                              "listen_port": 8136, "read_timeout_s": 600})
    endpoint = recorder.start()
    failures = 0
    try:
        with httpx.Client(trust_env=False, timeout=600) as client:
            for path, prompt in (
                ("chat/completions", {"messages": [{"role": "user", "content": "Reply exactly PROBE_OK."}]}),
                ("responses", {"input": "Reply exactly PROBE_OK."}),
            ):
                try:
                    response = client.post(endpoint + "/" + path,
                                           json={"model": args.model, "stream": True, **prompt})
                    print(json.dumps({"path": path, "status": response.status_code,
                                      "bytes": len(response.content)}))
                    if not response.is_success:
                        failures += 1
                        print(response.text[:2000])
                except httpx.HTTPError as exc:
                    failures += 1
                    print(f"{path}: {type(exc).__name__}: {exc}")
    finally:
        recorder.stop()
        print("Log:", recorder.log_path.resolve())
    print("HTTP probes only; this does not prove tool calling or task success.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
