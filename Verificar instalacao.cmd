@echo off
rem Confere Python, bibliotecas e OCR desta pasta e instala o que faltar.
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalador\verificar-instalacao.ps1"
