@echo off
REM Bouwt de nieuwste LLM Hub versie als Windows .exe met auto-update
pip install pyinstaller
pyinstaller --onefile --windowed --name LLMHub gui.py
copy /Y dist\LLMHub.exe .
echo Klaar: LLMHub.exe (startscherm + auto-update)
