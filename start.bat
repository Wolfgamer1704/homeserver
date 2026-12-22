@echo off
:: Startet den Homeserver ohne Docker (braucht .venv, Caddy und eine lokale PostgreSQL).
:: In den Ordner dieser Datei wechseln
cd /d "%~dp0"

:: Frontend (TypeScript) kompilieren, falls npm installiert ist
where npm >nul 2>nul && call npm --prefix typescript run build

:: Die lokale Test-Datenbank aus db_lokal.bat laeuft auf diesem Port (siehe compose.local.yaml)
set "DB_PORT=15432"

:: Datenbank auf den neuesten Stand bringen (Alembic-Migrationen)
.venv\Scripts\python.exe -m python.migrate

:: Caddy soll die App auf diesem Rechner ansprechen statt im Container
set "APP_HOST=127.0.0.1"

:: App und Caddy in eigenen Fenstern starten
start "Flask Login" cmd /k ".venv\Scripts\python.exe -m python.login"
start "Caddy" cmd /k "caddy run"

:: Kurz warten, dann die Seite im Browser oeffnen
timeout /t 3 /nobreak >nul
start "" "https://homeserver"
