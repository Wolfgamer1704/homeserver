@echo off
cd /d "C:\Users\FTester\Documents\GitHub\homeserver"

caddy stop

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'cmd.exe' -and ($_.CommandLine -like '*python\login.py*' -or $_.CommandLine -like '*caddy run*') } | ForEach-Object { taskkill /PID $_.ProcessId /T /F }"

echo Server beendet.
timeout /t 3 >nul