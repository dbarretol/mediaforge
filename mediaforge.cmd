@echo off
rem Double-click to start mediaforge, or drop a video on this file. It runs in its own window:
rem press Ctrl+C there to stop it. Arguments are passed on (--port N, --no-browser).
cd /d "%~dp0"
where uv >nul 2>nul || (echo uv is missing: https://docs.astral.sh/uv/ & pause & exit /b 1)
rem Not run from this batch file: Ctrl+C would then ask "Terminate batch job (Y/N)?".
set MEDIAFORGE_PAUSE=1
start "mediaforge" uv run python scripts\start.py %*
