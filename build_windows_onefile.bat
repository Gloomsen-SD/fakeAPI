@echo off
cd /d "%~dp0"
py -m pip install --upgrade pip
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --clean --onefile --console --add-data "fake_api/help.md;fake_api" --add-data "fake_api/dashboard.html;fake_api" --name fakeAPI_220b main.py
echo EXE: dist\fakeAPI_220b.exe
pause
