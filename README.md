# CodexProbe

This project implements [Task 07: Codex LLM Call Recorder](https://github.com/STAR-Computing/ProgrammingTask/blob/master/07_codex_llm_call_recorder.md)
from the [STAR-Computing ProgrammingTask repository](https://github.com/STAR-Computing/ProgrammingTask).

A local reverse proxy that records Codex LLM request and response bodies while
forwarding them to a configurable backend. The recorder does not execute tools;
Codex does. It does not convert Responses to Chat Completions or repair outputs.

Tested on Windows with Codex CLI 0.172.0 and Ollama 0.40.19. The local Qwen3
workflow uses the original recorder and a separate Ollama process with Go-template
rendering disabled. Other versions/models may require different server settings.

See the [GuideBook](docs/OPERATION_GUIDE.md) for installation, both backend workflows,
log inspection, testing and troubleshooting.

## Project layout

| Directory | Purpose |
|---|---|
| `src/codex_probe/` | Install recorder, SSE parser, schema and validator |
| `configs/` | Backend configurations and Ollama model settings |
| `scripts/` | Maintained Windows launchers and log-validation CLI |
| `examples/` | Public API demos, mock backend, task preparation and log inspection |
| `experiments/` | Optional backend diagnostics and adapting-proxy experiments |
| `tests/` | Python and offline-viewer tests |
| `tools/` | Standalone HTML viewer |
| `docs/` | Installation, operating instructions and troubleshooting |

Generated logs, task runs, model files and Codex login/session state are local
artifacts excluded by `.gitignore`. Old example launcher paths remain compatible.

## Install

Python 3.11+ and an existing Codex installation are required. In Windows CMD:

```bat
conda activate codex-probe
python -m pip install -e .
```

Alternatively create a venv and use its Python:

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

The remaining examples assume the selected environment provides `python`.
Run commands from the project root unless a step explicitly says otherwise.

## Public API

```python
from codex_probe import ProxyRecorder

recorder = ProxyRecorder({
    "backend_url": "http://127.0.0.1:11435/v1",
    "backend_name": "local-qwen",
    "listen_port": 8135,
    "read_timeout_s": 600,
    "log_dir": "locallogs",
})
endpoint = recorder.start()
# Configure Codex to use endpoint and run Codex in another process.
calls = recorder.stop()
```

`start()` returns the local `/v1` URL after startup. `stop()` closes the session
and returns records ordered by request arrival. Each instance is single-use.
Start a new instance for each Codex invocation.

| Configuration | Meaning |
|---|---|
| `backend_url` | Required upstream base URL; no credentials/query/fragment |
| `backend_name` | Label stored with each call |
| `listen_host` | Only `127.0.0.1` is accepted |
| `listen_port` | Default 8135 |
| `log_dir` | One session JSONL file here; relative to current working directory |
| `api_key_env` | Optional environment variable replacing upstream bearer auth |
| `read_timeout_s` | Upstream read timeout; default 30 seconds |
| `trust_env` | Honor HTTPX proxy/certificate environment settings; default false |
| `wire_api` | Optional declaration: `responses`, `chat`, or `chat_completions` (alias of `chat`); default null/autodetect |
| `seed` | Optional integer experiment seed metadata; default null. Never injected into requests |

The recorder accepts `wire_api` and `seed` for task-config compatibility.
`wire_api` declares the intended protocol; actual routing still follows the
client's endpoint unchanged. `chat_completions` is normalized to `chat`.
Codex's own provider must still be configured with the correct supported
`wire_api`. The recorder performs no protocol translation. A mismatch is saved
in the record's `warnings`, rather than silently rewriting the route.

For example, `"wire_api": "chat", "seed": 42` is valid recorder config. The seed
is experiment metadata, not an automatic model-sampling control: injecting it
would change the original request and some backends do not accept it. To request
seeded sampling, the caller must send a seed supported by the target backend.
The recorder preserves that value even when it differs from the configured
seed. It does not promise deterministic model output.

New logs include `protocol.configured`, `protocol.observed`, and
`reproducibility` (`configured_seed`, `request_seed`, `seed_injected: false`).
Older configs omitting both fields still work; older logs remain readable.
Other unknown recorder configuration keys are rejected.

## OpenAI / existing ChatGPT login

Terminal A:

```bat
python examples/account_proxy.py
```

Terminal B: clear a previous local-only home override to use the normal login.
Choose a model actually available to that account; this session verified
`gpt-6.1-sol` after upgrading Codex.

```bat
set "CODEX_HOME="
codex -m gpt-6.1-sol -c "model_provider='codex_probe'" -c "model_providers.codex_probe.name='CodexProbe'" -c "model_providers.codex_probe.base_url='http://127.0.0.1:8135/v1'" -c "model_providers.codex_probe.wire_api='responses'" -c "model_providers.codex_probe.requires_openai_auth=true" -c "model_providers.codex_probe.supports_websockets=false"
```

For a non-mutating tool check, ask Codex to actually execute
`echo TOOL_PROBE_OK_7391` and report its stdout and exit code. Do not count
merely printing the command as execution. Stop Terminal A with Ctrl+C after
Codex finishes and retain its printed log path. Account tokens are forwarded
but authorization headers are not recorded. `trust_env` is enabled for this
backend to honor local network configuration; TLS verification stays enabled.
![alt text](image-1.png)
## Local backend swap

Follow the [operating guide](docs/OPERATION_GUIDE.md). The successful route is:

```text
Codex -> recorder 127.0.0.1:8135/v1 -> Ollama 127.0.0.1:11435/v1 -> Qwen3 8B
```

The recorder implementation is unchanged. Swapping the backend means changing
its configuration, plus Codex's model and provider authentication settings.
The upstream server itself has a documented template setting.

The local Ollama service supports Chat Completions and Responses; current
Codex runs here use `wire_api='responses'` and `/v1/responses`. Both formats were
probed independently, but there is no protocol conversion in the recorder.
Provider/model activation uses CLI options; registration in `/model` is not
implemented, and Codex may warn that local model metadata is unavailable.
![alt text](image.png)
## Record shareable addition examples

Run `python scripts/run_addition_cases.py` to generate two real addition cases
with identical prompts: local Qwen3 and OpenAI through the existing ChatGPT login.
The local Ollama server on 11435 must already be running. The runner owns its
recorder on 8137. Private originals/auth state stay under ignored `locallogs/`;
redacted public candidates go under `examples/recorded_cases/`. Review before
staging; no Git upload is performed. See [case instructions](examples/recorded_cases/README.md).

## Inspect logs

For an interactive offline viewer, open `tools/log_viewer.html` in a modern
browser. Click **选择日志文件** (or drag in JSONL files), then use the dropdown
to switch between selected files. The page parses locally; no server or upload
is used. It provides request navigation, searchable interactions, tool arguments,
matched results/exit codes, error filters, and expandable complete raw records.
Original files are unchanged. Only the selected file is parsed at a time.

In Windows CMD you can open it with:

```bat
start "" tools\log_viewer.html
```

The viewer's JavaScript parser/interaction tests run separately from Python:

```bat
node tests/test_log_viewer.cjs examples/sample_logs/synthetic_session.jsonl
```

Use the exact file printed by the recording process:

```bat
python examples/view_log.py locallogs/ACTUAL_SESSION.jsonl
python examples/view_log.py locallogs/ACTUAL_SESSION.jsonl --view request
python examples/view_log.py locallogs/ACTUAL_SESSION.jsonl --view full
python examples/inspect_session.py locallogs/ACTUAL_SESSION.jsonl
python examples/inspect_latency.py locallogs/ACTUAL_SESSION.jsonl
```

Each JSONL line contains `session_id`, `sequence`, backend label/base URL,
request method/path/query, complete parsed request body and raw `body_base64`,
response status/raw `body_base64`, timing measurements, and transport errors.
For identity SSE it also stores framed events, a terminal-event flag, the
completed response snapshot, and function-call reconstruction where supported.
`response.sse.final_response.output` contains final messages/tool calls.
Base64 preserves the original bytes; it is encoding, not encryption.

Records are written on request/stream finalization, so concurrent calls can
appear out of sequence in the file. Sort by `sequence` for request arrival order;
that ordering does not mean overlapping requests executed serially.

`response.complete` means HTTP EOF, not task success. Likewise,
`tool_loop_observed` means a tool call matched a later request's tool result,
not that the result was successful. Inspect exit codes and independently test
edited files. Captured bodies may contain the full local context.

## Streaming and wire formats

The proxy forwards the original request body using HTTPX. For SSE it iterates
`aiter_raw()`, saves the bytes, feeds a separate incremental parser and yields
chunks without waiting for the full response. HTTP chunk boundaries may differ
across connections; response-body bytes are the fidelity target. Connection-
specific headers and Content-Length are handled for the new HTTP connection.

Responses uses `input`, output items such as `function_call`, and SSE events
such as `response.output_item.done` and `response.completed`. Tool results are
`function_call_output` items carrying a matching `call_id`. Chat Completions uses
`messages`, `choices[].message.tool_calls`, streamed `choices[].delta`, and
`role=tool` messages carrying `tool_call_id`. They are not interchangeable.

## Tests and mock demonstrations

```bat
python -m unittest discover -s tests -v
```

The current 52 automated tests cover config validation, header handling,
SSE framing/UTF-8 splits, Responses function arguments, call/result matching,
probe classification, and the experimental adapter policy. Five in-memory ASGI /
HTTPX mock round-trip tests exercise the actual forwarding route, verifying
request/response bytes, persisted body capture, seeded-request preservation,
protocol mismatch behavior, and SSE reassembly. They do not prove real-network
streaming latency or socket lifecycle behavior. The bundled call schema and its validator check required fields, types, Base64,
request-byte/JSON consistency, and per-session request sequence integrity.
Use `python scripts/validate_log.py locallogs/ACTUAL_SESSION.jsonl` after recording stops.

For manual byte-capture and stream demonstrations, run the mock in Terminal A:

```bat
python examples/mock_backend.py
```

Then in Terminal B, one at a time:

```bat
python examples/quickstart.py
python examples/streaming_quickstart.py
python examples/tools_quickstart.py
```

Stop the mock and any previous recorder before real backend experiments.
