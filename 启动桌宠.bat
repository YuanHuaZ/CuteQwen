@echo off
cd /d "%~dp0"
start "" wscript.exe "%~dp0launch.vbs"
exit /b 0
