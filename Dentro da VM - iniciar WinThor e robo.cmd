@echo off
cd /d "%~dp0"
if not exist "runtime\pythonw.exe" (
 echo Extraia o pacote Windows completo na pasta do aplicativo.
 pause
 exit /b 1
)
start "" "runtime\pythonw.exe" -E -s "windows\sessao316.py" vm
