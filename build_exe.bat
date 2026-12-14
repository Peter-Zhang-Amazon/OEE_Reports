@echo off
REM Builds dist\CP2_Report_Builder.exe. Run from this folder in a normal Command Prompt.
cd /d "%~dp0"
python -m venv .venv || goto :error
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || goto :error
pyinstaller --noconfirm --onefile --windowed --name CP2_Report_Builder --hidden-import openpyxl gui.py || goto :error
echo.
echo Done. Your program is dist\CP2_Report_Builder.exe
pause
exit /b 0
:error
echo Build failed. See the messages above.
pause
exit /b 1
