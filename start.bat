@echo off
:: Startet den Homeserver ohne Docker (braucht .venv, Caddy und eine lokale PostgreSQL).
:: In den Ordner dieser Datei wechseln
cd /d "%~dp0"

:: Caddy soll die App auf diesem Rechner ansprechen statt im Container
set "APP_HOST=127.0.0.1"

:: App und Caddy in eigenen Fenstern starten
start "Flask Login" cmd /k ".venv\Scripts\python.exe -m python.login"
start "Caddy" cmd /k "caddy run"

:: Kurz warten, dann die Seite im Browser oeffnen
timeout /t 3 /nobreak >nul
start "" "https://homeserver"
