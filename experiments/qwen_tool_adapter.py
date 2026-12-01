"""Opt-in constrained-tool experiment, with single or bounded multi-round mode.

Codex -> unchanged outer recorder -> adapting recorder -> Ollama.
The two logs preserve original and modified request payloads separately.
Only top-level exec_command/write_stdin functions are supported. No tool executes
here. Multi-round mode permits either a call or a final answer, with a call cap.
"""

from copy import deepcopy
import argparse
import json
import time

from starlette.requests import Request
from starlette.responses import JSONResponse

from codex_probe import ProxyRecorder


def multi_round_schema(names, final_only=False, allow_final=True):
    # Avoid unsupported regex shorthands and lazy quantifiers. Python regex
    # acceptance alone does not establish llama.cpp grammar compatibility.
    branches = [{"type": "string", "pattern":
                 '^<tool_call>\n\\{"name": "' + name
                 + '", "arguments": .*\\}\n</tool_call>$'} for name in names]
    final = {"type": "string", "pattern": '^<final_answer>.*</final_answer>$'}
    return final if final_only else {"anyOf": branches + ([final] if allow_final else [])}


def adapt_payload(original, *, multi_round=False, max_tool_rounds=8, require_passing_tests=False):
    payload = deepcopy(original)
    inputs = payload.get("input", [])
    if not isinstance(inputs, list):
        raise ValueError("This experiment requires explicit Responses input history")
    if multi_round:
        functions = [tool for tool in payload.get("tools", [])
                     if tool.get("type") == "function"
                     and tool.get("name") in {"exec_command", "write_stdin"}]
        # Chunk IDs identify output chunks, not live sessions. Only expose
        # polling when a recent tool result explicitly returned a session ID.
        import re
        live_session = False
        for item in reversed(inputs):
            if isinstance(item, dict) and item.get("type") == "function_call_output":
                output = item.get("output", "")
                if isinstance(output, str):
                    live_session = bool(re.search(r"(?:Process running with session ID|session_id[\"\s:]+)\s*\d+", output))
                break
        if not live_session:
            functions = [tool for tool in functions if tool.get("name") != "write_stdin"]
        existing = payload.get("text", {}).get("format", {})
        if (not functions or payload.get("tool_choice") == "none"
                or (existing and existing.get("type") != "text")):
            return payload, "auxiliary-passthrough"
        last_user = max((index for index, item in enumerate(inputs)
                         if isinstance(item, dict) and item.get("role") == "user"), default=-1)
        if last_user < 0:
            raise ValueError("Multi-round experiment requires an explicit user message")
        # This fixture needs ordinary commands in its current working directory.
        # Exclude optional permission controls from the model-facing schema;
        # Codex's original execution schema and approval policy remain intact.
        for tool in functions:
            if tool["name"] == "exec_command":
                tool["parameters"] = {
                    "type": "object", "properties": {"cmd": {
                        "type": "string", "description": "Command to execute in the current task directory."}},
                    "required": ["cmd"], "additionalProperties": False}
        rounds = sum(isinstance(item, dict) and item.get("type") == "function_call"
                     for item in inputs[last_user + 1:])
        final_only = rounds >= max_tool_rounds
        tests_passed = False
        for item in inputs[last_user + 1:]:
            if isinstance(item, dict) and item.get("type") == "function_call_output":
                output = item.get("output", "")
                if isinstance(output, str) and re.search(r"Ran 4 tests?\b", output):
                    tests_passed = (bool(re.search(r"(?m)^OK\s*$", output))
                                    and "Process exited with code 0" in output)
        allow_final = not require_passing_tests or tests_passed
        if require_passing_tests and final_only and not tests_passed:
            raise ValueError(
                "Task incomplete: tool-call budget exhausted without observed 4 passing tests. "
                "No model success summary was generated. Run verify_coding_task.py independently.")
        payload["tools"] = [] if final_only else functions
        payload.pop("tool_choice", None)
        payload.pop("parallel_tool_calls", None)
        payload.setdefault("text", {})["format"] = {
            "type": "json_schema", "name": "bounded_agent_output",
            "schema": multi_round_schema([tool["name"] for tool in functions], final_only, allow_final)}
        payload["input"].append({"role": "developer", "content":
            'Experimental backend format: choose either a tool call or final answer. '
            'For a tool call output <tool_call> followed by a newline, '
            '{"name": "exec_command", "arguments": {"cmd": "YOUR COMMAND"}}, '
            'then a newline and </tool_call>. Use write_stdin with its own schema '
            'only when polling an actual running session. For a final answer output '
            '<final_answer>your single-line summary</final_answer>. Continue using tools while '
            'work remains. After each tool result decide whether another call is needed. '
            'For exec_command arguments supply ONLY cmd. Do not supply justification, '
            'sandbox_permissions, workdir, or shell. Commands run in the task directory '
            'under existing sandbox permissions; do not request elevated permissions. '
            'Use PowerShell syntax. Read TASK.md using Get-Content TASK.md, then follow it. '
            'For multiple files use Get-Content -LiteralPath TASK.md,calculator.py,test_calculator.py '
            '(commas are required); do not use Get-Content TASK.md calculator.py test_calculator.py. '
            'Correct syntax errors instead of repeating the same failed command. '
            'Chunk ID is not a process session ID. Do not poll completed commands. '
            'You are executing the coding task, not reviewing it. Failing baseline tests '
            'are expected and are not a reason to stop. Read the source and test files, '
            'edit the implementation with exec_command, then rerun the tests. '
            'Do not finish merely by listing failures or saying the code needs fixing. '
            'A completed repair requires an actual file edit and observed passing tests; '
            'Do not launch Notepad, Notepad++, VS Code, or other interactive editors. '
            'Write the file directly using Set-Content -LiteralPath calculator.py -Value '
            "@('source line 1','source line 2') -Encoding UTF8, replacing those example lines "
            'with your complete corrected Python source. Then rerun tests. '
            'if a command genuinely blocks progress, report that concrete error. '
            'Do not claim a test passed without observed test output. '
            + ('Tool budget reached; report actual progress and remaining work.' if final_only else '')})
        return payload, f"multi-round-{rounds}" + ("-final-only" if final_only else "")
    latest = None
    for item in reversed(inputs):
        if not isinstance(item, dict):
            continue
        if item.get("type") in {"function_call_output", "custom_tool_call_output"}:
            latest = "tool_result"
            break
        if item.get("role") == "user":
            latest = "user"
            break
    if latest == "tool_result":
        # Bounded experiment: after one tool round, allow a final text answer.
        payload["tools"] = []
        payload.pop("tool_choice", None)
        payload.pop("parallel_tool_calls", None)
        return payload, "final-answer"
    if latest != "user":
        raise ValueError("No explicit latest user message or tool result")
    tools = [tool for tool in payload.get("tools", [])
             if tool.get("type") == "function" and tool.get("name") == "exec_command"]
    if len(tools) != 1:
        raise ValueError("Expected one top-level exec_command function; other tool layouts unsupported")
    existing = payload.get("text", {}).get("format", {})
    if existing and existing.get("type") != "text":
        raise ValueError("Refusing to replace an existing structured-output format")
    if payload.get("tool_choice") == "none":
        raise ValueError("Request disables tools")
    payload["tools"] = tools
    payload.pop("tool_choice", None)
    payload.pop("parallel_tool_calls", None)
    payload.setdefault("text", {})["format"] = {
        "type": "json_schema", "name": "single_command_tool",
        "schema": {"type": "string", "pattern":
                   r'^<tool_call>\n\{"name": "exec_command", "arguments": .*?\}\n</tool_call>$'},
    }
    return payload, "constrained-command"


class ExperimentalAdapter(ProxyRecorder):
    multi_round = False
    max_tool_rounds = 8
    require_passing_tests = False

    async def _forward(self, request):
        if request.method != "POST" or not request.url.path.endswith("/responses"):
            return await super()._forward(request)
        try:
            original = json.loads(await request.body())
            payload, phase = adapt_payload(original, multi_round=self.multi_round,
                                           max_tool_rounds=self.max_tool_rounds,
                                           require_passing_tests=self.require_passing_tests)
        except (ValueError, TypeError, AttributeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        print(f"ADAPTER phase={phase}", flush=True)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        scope = dict(request.scope)
        scope["headers"] = [(k, v) for k, v in scope["headers"]
                            if k.lower() != b"content-length"]
        scope["headers"].append((b"content-length", str(len(body)).encode("ascii")))
        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}
        return await super()._forward(Request(scope, receive))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--multi-round", action="store_true",
                        help="Allow constrained tool OR final-answer output on each round")
    parser.add_argument("--max-tool-rounds", type=int, choices=range(1, 17), default=8)
    parser.add_argument("--require-passing-tests", action="store_true",
                        help="Fixture-only: require 4 passing tests; stop with error at budget exhaustion")
    args = parser.parse_args()
    adapter = ExperimentalAdapter({"backend_url": "http://127.0.0.1:11434/v1",
                                   "backend_name": "ollama-after-explicit-adaptation",
                                   "listen_port": 8139, "read_timeout_s": 600})
    adapter.multi_round = args.multi_round
    adapter.max_tool_rounds = args.max_tool_rounds
    adapter.require_passing_tests = args.require_passing_tests
    recorder = ProxyRecorder({"backend_url": "http://127.0.0.1:8139/v1",
                              "backend_name": "experimental-multi-round-adapter" if args.multi_round
                              else "experimental-single-command-adapter",
                              "listen_port": 8135, "read_timeout_s": 610})
    try:
        adapter.start()
        print("Codex endpoint:", recorder.start(), flush=True)
        print("Original request log:", recorder.log_path.resolve(), flush=True)
        print("Adapted request log:", adapter.log_path.resolve(), flush=True)
        print(f"EXPERIMENT ONLY: multi_round={args.multi_round}, "
              f"max_tool_rounds={args.max_tool_rounds}", flush=True)
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        recorder.stop()
        adapter.stop()


if __name__ == "__main__":
    main()
