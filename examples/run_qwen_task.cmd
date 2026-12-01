@echo off
rem Compatibility launcher; use scripts\run_qwen_task.cmd for new workflows.
call "%~dp0..\scripts\run_qwen_task.cmd" %*
exit /b %ERRORLEVEL%
