"""Run identical local/OpenAI Codex tasks; keep originals private and export redacted copies.

Run in the user's CMD, outside the restricted assistant execution environment.
OpenAI defaults to the existing ChatGPT-account login, not an API-key experiment.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
from uuid import uuid4

import httpx

from codex_probe import ProxyRecorder
from codex_probe.public_export import export_public_session, redact_text


ROOT = Path(__file__).resolve().parents[1]
PROMPT = """在当前目录创建 add.py，实现 add(a, b)，返回两个数的和。
创建 test_add.py，使用 unittest 编写至少五个测试，覆盖正数、负数、正负混合、零和小数。
实际调用工具写入文件，保存为 UTF-8 编码，并运行 python -m unittest -v。
如果失败，修复后重新运行。最后根据实际输出报告结果。
所有操作都在当前工作目录内，使用默认沙箱权限。调用命令工具时省略 justification 和 sandbox_permissions，不要申请提权。
"""


def find_codex():
    native = shutil.which("codex.exe")
    if native:
        return native
    shim = shutil.which("codex.cmd")
    if shim:
        package = Path(shim).parent / "node_modules" / "@openai" / "codex"
        candidates = list(package.glob("**/codex.exe")) if package.exists() else []
        if candidates:
            return str(candidates[0])
    raise RuntimeError("Native codex.exe not found. Pass --codex-exe with the installed executable path.")


def read_generated_source(path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return raw.decode("utf-32")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def inspect_session(records):
    issued, matched = {}, set()
    for row in sorted(records, key=lambda value: value["sequence"]):
        for item in (row["request"].get("body") or {}).get("input", []):
            if item.get("type") in {"function_call_output", "custom_tool_call_output"}:
                identity = item.get("call_id")
                if identity in issued and issued[identity] < row["sequence"]:
                    matched.add(identity)
        sse = (row.get("response") or {}).get("sse") or {}
        final = sse.get("final_response") or {}
        for item in final.get("output", []):
            if item.get("type") in {"function_call", "custom_tool_call"} and item.get("call_id"):
                issued.setdefault(item["call_id"], row["sequence"])
    return {"model_requests": len(records), "tool_calls": len(issued),
            "matched_results": len(matched), "tool_loop_observed": bool(matched)}


def run_process(command, *, directory, environment, output, timeout=900):
    try:
        result = subprocess.run(command, cwd=directory, env=environment, capture_output=True,
                                encoding="utf-8", errors="replace", timeout=timeout)
        text = result.stdout + "\n" + result.stderr
        output.write_text(text, encoding="utf-8")
        return result.returncode, text
    except subprocess.TimeoutExpired as exc:
        def decode(value):
            return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""
        text = decode(exc.stdout) + decode(exc.stderr) + "\nTimed out; task not verified."
        output.write_text(text, encoding="utf-8")
        return 124, text


def run_case(name, model, args, private_root, public_root, codex, auth_source):
    private = private_root / name
    workspace = private / "workspace"
    home = private / "codex-home"
    workspace.mkdir(parents=True)
    home.mkdir()
    (home / "config.toml").write_text(
        "[windows]\nsandbox = " + json.dumps(args.windows_sandbox) + "\n", encoding="utf-8")
    if name == "openai":
        # Never print auth contents or copy it into any publishable directory.
        shutil.copyfile(auth_source, home / "auth.json")
    environment = dict(os.environ)
    environment["CODEX_HOME"] = str(home)
    environment.pop("OPENAI_API_KEY", None)
    backend = args.local_url if name == "local" else "https://chatgpt.com/backend-api/codex"
    recorder = ProxyRecorder({"backend_url": backend,
                              "backend_name": "local-qwen3" if name == "local" else "openai-chatgpt-account",
                              "wire_api": "responses", "listen_port": args.port,
                              "trust_env": name == "openai", "read_timeout_s": 600,
                              "log_dir": private / "raw"})
    endpoint = recorder.start()
    command = [codex, "-C", str(workspace), "-m", model,
               "-c", "model_provider='codex_probe'",
               "-c", "model_providers.codex_probe.name='Recorded addition case'",
               "-c", f"model_providers.codex_probe.base_url='{endpoint}'",
               "-c", "model_providers.codex_probe.wire_api='responses'",
               "-c", f"model_providers.codex_probe.requires_openai_auth={'true' if name == 'openai' else 'false'}",
               "-c", "model_providers.codex_probe.supports_websockets=false",
               "-c", "model_reasoning_effort='none'" if name == "local" else "model_reasoning_effort='low'",
               "-c", "web_search='disabled'",
               "-c", "model_providers.codex_probe.request_max_retries=0",
               "-c", "model_providers.codex_probe.stream_max_retries=0"]
    if name == "local":
        command.extend(["-c", "model_context_window=16384"])
    command.extend(["exec", "--skip-git-repo-check", "--sandbox", "workspace-write", PROMPT])
    print(f"\n=== {name}: {model} ===", flush=True)
    print("Running Codex. A dedicated private home and empty workspace are used.", flush=True)
    try:
        exit_code, console = run_process(command, directory=ROOT, environment=environment,
                                          output=private / "codex-console.txt")
        print(console, flush=True)
    finally:
        records = recorder.stop()
    test_exit, tests = run_process([sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_add.py", "-v"],
                                   directory=workspace, environment=environment,
                                   output=private / "independent-tests.txt", timeout=30)
    # Independent fixed checks complement tests authored by the model.
    checks = """from add import add
cases=[(2,3,5),(-2,-3,-5),(-2,3,1),(0,0,0),(0,4,4),(1.5,2.5,4.0),(10**12,1,10**12+1)]
for a,b,want in cases:
    assert add(a,b)==want,(a,b,want)
print('7 fixed addition checks passed')
"""
    check_exit, fixed = run_process([sys.executable, "-c", checks], directory=workspace,
                                    environment=environment, output=private / "fixed-checks.txt", timeout=30)
    import re
    count_match = re.search(r"Ran (\d+) tests?", tests)
    tests_run = int(count_match[1]) if count_match else 0
    summary = inspect_session(records)
    success = (exit_code == 0 and test_exit == 0 and tests_run >= 5 and check_exit == 0
               and summary["tool_loop_observed"] and (workspace / "add.py").is_file())
    destination = public_root / name
    exported = export_public_session(recorder.log_path, destination / "session.jsonl")
    for filename in ("add.py", "test_add.py"):
        source = workspace / filename
        if source.exists():
            (destination / filename).write_text(redact_text(read_generated_source(source)), encoding="utf-8")
    (destination / "test-results.txt").write_text(redact_text(tests + "\n" + fixed), encoding="utf-8")
    report = {"case": name, "model": model, "backend": backend,
              "reasoning_effort": "none" if name == "local" else "low",
              "windows_sandbox": args.windows_sandbox,
              "openai_auth": "ChatGPT account" if name == "openai" else "none",
              "codex_exit_code": exit_code, "independent_test_exit_code": test_exit,
              "model_authored_tests_run": tests_run, "fixed_checks_exit_code": check_exit,
              "verified_success": success, "session": summary, "publication": exported}
    (destination / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{name}: verified_success={success}; tests={tests_run}; matched={summary['matched_results']}", flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-model", default="qwen3-codex-local")
    parser.add_argument("--openai-model", default="gpt-6.1-sol")
    parser.add_argument("--local-only", action="store_true", help="Debug local model only; keep results private and skip OpenAI")
    parser.add_argument("--local-url", default="http://127.0.0.1:11435/v1")
    parser.add_argument("--port", type=int, default=8137)
    parser.add_argument("--codex-exe")
    parser.add_argument("--auth-home", type=Path,
                        default=Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".codex")
    args = parser.parse_args()
    codex = args.codex_exe or find_codex()
    auth_source = args.auth_home / "auth.json"
    if not args.local_only and not auth_source.is_file():
        parser.error("ChatGPT auth.json not found; log in normally or pass --auth-home. Do not place tokens in public files.")
    args.windows_sandbox = None
    for config_file in (ROOT / "local-codex-home" / "config.toml", args.auth_home / "config.toml"):
        if config_file.is_file():
            mode = tomllib.loads(config_file.read_text(encoding="utf-8")).get("windows", {}).get("sandbox")
            if mode in {"elevated", "unelevated"}:
                args.windows_sandbox = mode
                break
    if args.windows_sandbox is None:
        parser.error("Configure the Codex Windows sandbox once before running these cases; no bypass is used.")
    # Preflight local server without using system HTTP proxies.
    with httpx.Client(trust_env=False, timeout=10) as client:
        response = client.get(args.local_url.rstrip("/") + "/models")
        response.raise_for_status()
        models = [item.get("id") for item in response.json().get("data", [])]
        # Ollama lists untagged aliases with the default :latest tag.
        # Inspect only the last path component so registry ports remain valid.
        requested = args.local_model
        canonical = requested if ":" in requested.rsplit("/", 1)[-1] else requested + ":latest"
        match = next((model for model in models if isinstance(model, str) and
                      (model if ":" in model.rsplit("/", 1)[-1] else model + ":latest") == canonical), None)
        if match is None:
            parser.error(f"Local model {requested!r} missing at {args.local_url}. Available models: {models}")
        args.local_model = match
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:6]
    private_root = ROOT / "locallogs" / "addition_cases" / run_id
    public_root = ROOT / "examples" / "recorded_cases" / run_id
    reports = []
    cases = [("local", args.local_model)]
    if not args.local_only:
        cases.append(("openai", args.openai_model))
    for name, model in cases:
        try:
            reports.append(run_case(name, model, args, private_root, public_root, codex, auth_source))
        except Exception as exc:
            report = {"case": name, "model": model, "verified_success": False,
                      "error": redact_text(f"{type(exc).__name__}: {exc}")}
            reports.append(report)
            public_root.mkdir(parents=True, exist_ok=True)
            print(f"{name} failed: {report['error']}", flush=True)
    manifest = {"created_utc": datetime.now(timezone.utc).isoformat(), "task": PROMPT,
                "guided_execution_demo": False,
                "task_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
                "same_task_prompt": True, "local_only_debug": args.local_only, "cases": reports,
                "note": "Real redacted sessions, not synthetic. Not a controlled model-ranking benchmark. Review before git add."}
    (public_root / "comparison.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.local_only:
        archived = private_root / "local-debug-candidates"
        shutil.move(str(public_root), str(archived))
        print("\nLocal-only debug results (private):", archived)
        return 0 if reports[0]["verified_success"] else 1
    if not all(report["verified_success"] for report in reports):
        archived = private_root / "failed-public-candidates"
        shutil.move(str(public_root), str(archived))
        print("\nAt least one case failed. Candidates retained privately:", archived)
        print("No failed run was left in examples/recorded_cases/. Fix the error and run again.")
        return 1
    print("\nPublic candidates:", public_root)
    print("Private originals and auth state remain under ignored locallogs/.")
    print("No git add, commit or push was performed. Review both session.jsonl files in the HTML viewer before publishing.")
    return 0 if all(report["verified_success"] for report in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
