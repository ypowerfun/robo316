@echo off
rem Calibracao guiada das telas da 316 com o Python do aplicativo.
cd /d "%~dp0"
set "TCL_LIBRARY=%~dp0runtime\tcl\tcl8.6"
set "TK_LIBRARY=%~dp0runtime\tcl\tk8.6"
if not exist "%~dp0runtime\python.exe" (
  echo O Python do aplicativo nao foi encontrado. Execute "Verificar instalacao.cmd".
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -E -s "%~dp0calibrar.py" %*
