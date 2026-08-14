@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"
if not exist "%PYTHON_EXE%" (
    echo Python 3.12 was not found.
    echo Install Python 3.12 from python.org, including Tcl/Tk, then run this file again.
    goto :error
)

if not exist ".venv312\Scripts\python.exe" (
    "%PYTHON_EXE%" -m venv .venv312
    if errorlevel 1 goto :error
)

call ".venv312\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :error
python -m pip install -r requirements.txt
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean --onefile --windowed --name FeederController --icon assets\sunflower_seed.ico --add-data "assets\sunflower_seed.png;assets" feeder_controller.py
if errorlevel 1 goto :error

echo.
echo Build complete: %CD%\dist\FeederController.exe
pause
exit /b 0

:error
echo.
echo Build failed. Review the messages above.
pause
exit /b 1
