@echo off
REM Double-click this to start the AV1 Encoder web app on Windows.
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src;%PYTHONPATH%"
python -m webui.launcher %*
pause
