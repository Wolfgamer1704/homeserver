@echo off
cd /d "C:\Users\FTester\Documents\GitHub\homeserver"

start "Flask Login" cmd /k ".venv\Scripts\python.exe -m python.login"
start "Caddy" cmd /k "caddy run"

timeout /t 3 /nobreak >nul
start "" "https://homeserver"