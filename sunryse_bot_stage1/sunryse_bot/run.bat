@echo off
cd /d "%~dp0"
:loop
.venv\Scripts\python -m bot.main
timeout /t 10
goto loop
