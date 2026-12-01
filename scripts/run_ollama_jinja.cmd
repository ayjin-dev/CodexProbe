@echo off
setlocal
rem Separate process/port; no persistent environment or global config changes.
set "OLLAMA_HOST=127.0.0.1:11435"
set "OLLAMA_GO_TEMPLATE=false"
echo Experimental Ollama server on 127.0.0.1:11435 with Go templates disabled.
echo Keep this window open. Ctrl+C stops this process.
call ollama serve
exit /b %ERRORLEVEL%
