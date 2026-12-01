@echo off
rem Compatibility launcher; use scripts\run_ollama_jinja.cmd for new workflows.
call "%~dp0..\scripts\run_ollama_jinja.cmd" %*
exit /b %ERRORLEVEL%
