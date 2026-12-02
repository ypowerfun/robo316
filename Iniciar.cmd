@echo off
cd /d "%~dp0"
if exist "Pedido Automatico 316.exe" (
  start "" "Pedido Automatico 316.exe"
  exit /b 0
)
if not exist ".venv\Scripts\python.exe" (
  echo Instale as dependencias conforme o README antes da primeira abertura.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
