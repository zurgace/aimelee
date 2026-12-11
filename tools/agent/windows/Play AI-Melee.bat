@echo off
REM Starts AI-Melee with the log in this console window (AI-Melee.exe is the
REM usual way, with the launcher window; see README-AI-Melee.txt).
REM Extra arguments go to play.py, for example: "Play AI-Melee.bat" --quick
setlocal
cd /d "%~dp0"

if not exist python\python.exe (
    echo Can't find AI-Melee's own Python ^(the python folder^). Extract the whole zip again.
    echo.
    pause
    exit /b 1
)

python\python.exe ai-melee\play.py %*
if errorlevel 1 (
    echo.
    echo AI-Melee stopped with an error; the message above says what is missing.
    pause
)
