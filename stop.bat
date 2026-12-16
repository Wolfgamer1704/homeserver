@echo off
:: Beendet den mit start.bat gestarteten Homeserver.
:: In den Ordner dieser Datei wechseln
cd /d "%~dp0"

caddy stop

:: Die beiden Fenster von App und Caddy schliessen
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'cmd.exe' -and ($_.CommandLine -like '*python.login*' -or $_.CommandLine -like '*caddy run*') } | ForEach-Object { taskkill /PID $_.ProcessId /T /F }"

echo Server beendet.
timeout /t 3 >nul
