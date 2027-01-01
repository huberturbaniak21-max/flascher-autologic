@echo off
setlocal
cd /d "%~dp0"
set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
set "PYTHON=%~dp0.venv\Scripts\python.exe"

if exist "%PYTHON%" (
    "%PYTHON%" -c "import PySide6, pyqtgraph, serial" >nul 2>&1
    if errorlevel 1 set "PYTHONW="
)

if not defined PYTHONW set "PYTHONW=%LOCALAPPDATA%\AUTO_LOGIC_MS4X.venv\Scripts\pythonw.exe"

if exist "%PYTHONW%" (
    set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
    start "AUTO_LOGIC MS4X" "%PYTHONW%" -m autologic_ms4x.app
    exit /b 0
)

echo Nie znaleziono srodowiska aplikacji z PySide6, pyqtgraph i pyserial.
echo Przeczytaj sekcje Uruchomienie w README.md i uruchom instalacje zaleznosci.
pause
