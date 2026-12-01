@echo off
setlocal
if "%~1"=="" (
  echo Usage: examples\run_qwen_task.cmd examples\runs\TASK_DIRECTORY [MODEL] [CONTEXT]
  exit /b 2
)
set "PROBE_ROOT=%~dp0.."
set "PROBE_MODEL=qwen-codex-local"
if not "%~2"=="" set "PROBE_MODEL=%~2"
set "PROBE_CONTEXT=32768"
if not "%~3"=="" set "PROBE_CONTEXT=%~3"
for %%I in ("%~1") do set "PROBE_TASK=%%~fI"
if not exist "%PROBE_TASK%\TASK.md" (
  echo TASK.md missing in "%PROBE_TASK%".
  exit /b 2
)
if not exist "%PROBE_TASK%\test_calculator.py" (
  echo test_calculator.py missing in "%PROBE_TASK%".
  exit /b 2
)
rem Separate home prevents inheriting global MCP/plugin/provider configuration.
set "CODEX_HOME=%PROBE_ROOT%\local-codex-home"
if not exist "%CODEX_HOME%" mkdir "%CODEX_HOME%"
echo Task: %PROBE_TASK%
echo Isolated Codex home: %CODEX_HOME%
call codex -C "%PROBE_TASK%" -m "%PROBE_MODEL%" -c "model_provider='codex_probe'" -c "model_providers.codex_probe.name='Local Qwen via CodexProbe'" -c "model_providers.codex_probe.base_url='http://127.0.0.1:8135/v1'" -c "model_providers.codex_probe.wire_api='responses'" -c "model_providers.codex_probe.requires_openai_auth=false" -c "model_providers.codex_probe.supports_websockets=false" -c "model_providers.codex_probe.request_max_retries=0" -c "model_providers.codex_probe.stream_max_retries=0" -c "model_context_window=%PROBE_CONTEXT%" -c "model_reasoning_effort='none'" -c "web_search='disabled'" exec --skip-git-repo-check --sandbox workspace-write "Complete the repair yourself using tools, not just a diagnosis. First execute this exact PowerShell command to read the files: Get-Content -LiteralPath TASK.md,calculator.py,test_calculator.py. Multiple PowerShell paths must be comma-separated, not space-separated. Run python -m unittest -v to observe the expected failures. Then edit calculator.py using a PowerShell command to fix mean(). For a small repair prefer a short literal replacement command: (Get-Content -Raw -LiteralPath calculator.py).Replace('EXACT_OLD_TEXT','CORRECTED_TEXT') | Set-Content -LiteralPath calculator.py -Encoding UTF8. Determine the old and corrected expressions yourself from the code and tests. Do not rewrite the whole file unnecessarily. Keep tool arguments short and valid JSON. No interactive editors. Do not modify test_calculator.py or baseline.json. Run python -m unittest -v again. Continue until all four tests pass, or report a concrete command error that blocks progress. A baseline failure is expected; do not stop after describing it. If a command has a syntax error, correct the command before retrying; do not repeat an identical failed command. In your final answer state what you actually changed and the observed before and after test results."
exit /b %ERRORLEVEL%
