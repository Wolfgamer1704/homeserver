@echo off
:: Startet die lokale Test-Datenbank (PostgreSQL in Docker) und legt die Tabellen per Alembic an.
:: Braucht Docker Desktop und die Datei .env mit homeserver_login_password.
title Homeserver - Lokale Datenbank

:: In den Ordner dieser Datei wechseln
cd /d "%~dp0"

:: Die App und die Migration verbinden sich mit diesem Port (siehe compose.local.yaml)
set "DB_PORT=15432"

echo Starte PostgreSQL (Container homeserver-db) auf localhost:%DB_PORT% ...
docker compose -f compose.yaml -f compose.local.yaml up -d --wait db
if errorlevel 1 (
    echo Die Datenbank konnte nicht gestartet werden. Laeuft Docker Desktop?
    pause
    exit /b 1
)

echo Spiele die Migrationen ein ...
.venv\Scripts\python.exe -m python.migrate
if errorlevel 1 (
    echo Die Migration ist fehlgeschlagen. Die Meldung steht weiter oben.
    pause
    exit /b 1
)

echo Fertig. Die lokale Datenbank laeuft und ist auf dem neuesten Stand.
pause
