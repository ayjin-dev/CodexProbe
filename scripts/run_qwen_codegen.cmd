@echo off
setlocal
set "PROBE_ROOT=%~dp0.."
set "CODEX_HOME=%PROBE_ROOT%\local-codex-home"
if not exist "%CODEX_HOME%" mkdir "%CODEX_HOME%"
call codex -C "%PROBE_ROOT%" -m qwen-codex-local -c "model_provider='codex_probe'" -c "model_providers.codex_probe.name='Local Qwen via CodexProbe'" -c "model_providers.codex_probe.base_url='http://127.0.0.1:8135/v1'" -c "model_providers.codex_probe.wire_api='responses'" -c "model_providers.codex_probe.requires_openai_auth=false" -c "model_providers.codex_probe.supports_websockets=false" -c "model_providers.codex_probe.request_max_retries=0" -c "model_providers.codex_probe.stream_max_retries=0" -c "model_context_window=32768" -c "model_reasoning_effort='none'" -c "web_search='disabled'" exec --skip-git-repo-check --sandbox read-only "This is a self-contained code-generation task. Do not call any tools, inspect files, run commands, or edit files. All requirements are here: Write a Python function mean(values) that returns the arithmetic mean of a list of numbers. For an empty list, raise ValueError. Support positive, negative, and fractional numbers. Use only Python built-ins. Output only the Python source code, without Markdown fences or explanation."
exit /b %ERRORLEVEL%
