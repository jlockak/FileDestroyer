@echo off
:: Set the working directory to the folder where this batch file is located
cd /d "%~dp0"

:: Check if a local virtual environment exists. If so, use its windowless python.
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py
) else (
    :: Fallback to the system's global python installation
    start "" pythonw main.py
)