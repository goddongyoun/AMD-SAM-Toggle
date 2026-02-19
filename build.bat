@echo off
chcp 65001 >nul 2>&1
echo Building AMD SAM Control...
pip install -r requirements.txt
pyinstaller --onefile --uac-admin --name=SamOnOff main.py
echo.
echo Done: dist\SamOnOff.exe
pause
