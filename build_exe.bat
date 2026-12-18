@echo off
rem Builds dist\CPMS.exe. Run inside the virtual environment.
cd /d "%~dp0"
python -m pip install -q -r requirements-build.txt || exit /b 1
python -m PyInstaller --noconfirm --clean --onefile --name CPMS --icon docs\icon.png ^
  --add-data "cpms\views\templates;cpms\views\templates" ^
  --add-data "cpms\views\static;cpms\views\static" ^
  --add-data "cpms\data;cpms\data" ^
  --add-data "cpms\repositories\schema.sql;cpms\repositories" ^
  --exclude-module tkinter --exclude-module PIL desktop.py || exit /b 1
echo Done: dist\CPMS.exe
