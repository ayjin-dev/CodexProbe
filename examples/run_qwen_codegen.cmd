@echo off
rem Compatibility launcher; use scripts\run_qwen_codegen.cmd for new workflows.
call "%~dp0..\scripts\run_qwen_codegen.cmd" %*
exit /b %ERRORLEVEL%
