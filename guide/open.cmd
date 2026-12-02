@echo off
rem Serves the study guide on http://localhost:8765 and opens it.
rem Ollama only accepts browser requests from localhost, which is why this is served
rem instead of opened as a file. Close this window to stop the server.
cd /d "%~dp0"
set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
start "" http://localhost:8765/
"%PY%" -m http.server 8765 --bind 127.0.0.1
