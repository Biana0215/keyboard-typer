@echo off
rem Portable launcher: run the app from source without installing it.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"

where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 -m keyboard_typer
    exit /b 0
)

where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw -m keyboard_typer
    exit /b 0
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3 -m keyboard_typer
    goto :done
)

python -m keyboard_typer
if errorlevel 1 (
    echo.
    echo Python 3.9+ not found. Install it from https://www.python.org/downloads/
    pause
)

:done
endlocal
