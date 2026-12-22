@echo off
:: Legt einen neuen Benutzer in der lokalen Test-Datenbank an (python/new_user.py).
:: Die Datenbank muss vorher mit db_lokal.bat gestartet worden sein.
:: Fuer den Homeserver selbst gibt es newUser.bat (per SSH).
title Homeserver - Neuen User lokal anlegen

:: In den Ordner dieser Datei wechseln
cd /d "%~dp0"

:: Gleicher Port wie in compose.local.yaml, db_lokal.bat und start.bat
set "DB_PORT=15432"

.venv\Scripts\python.exe -m python.new_user

echo.
pause
