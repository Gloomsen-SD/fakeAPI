@echo off
cd /d "%~dp0"
py -m pip install --upgrade pip
py -m pip install pyinstaller customtkinter
py -m PyInstaller --noconfirm --clean --onefile --windowed --icon assets/app.ico --add-data "assets;assets" --collect-all customtkinter --add-data "fake_api/help.md;fake_api" --add-data "fake_api/dashboard.html;fake_api" --name fakeAPI_021b main.py
echo EXE: dist\fakeAPI_021b.exe
pause
