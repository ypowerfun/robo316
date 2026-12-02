@echo off
cd /d "%~dp0"
if not exist "runtime\python.exe" (
 echo Extraia os arquivos do ZIP na pasta que contem Pedido Automatico 316.exe e runtime.
 pause
 exit /b 1
)
"runtime\python.exe" -E -s diagnostico_comandos.py
pause
