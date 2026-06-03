@echo off
chcp 65001 >nul
cd /d "%~dp0"
wscript.exe "%~dp0scripts\start_hidden.vbs"
exit /b
