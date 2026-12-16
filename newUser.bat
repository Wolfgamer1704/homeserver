@echo off
:: Legt per SSH einen neuen Benutzer auf dem Homeserver an (python/new_user.py).
title Homeserver - Neuen User anlegen

:loop
echo Versuche, Verbindung zum Homeserver ueber Tailscale aufzubauen...

:: Hier nutzen wir die 100er-IP von Tailscale.
:: -t wird gebraucht, damit Rueckfragen und die unsichtbare Passwort-Eingabe funktionieren.
ssh -t -o ConnectTimeout=5 serveradmin@100.99.169.53 "docker exec -it homeserver-app python -m python.new_user"

set "ERGEBNIS=%errorlevel%"

:: 255 = ssh konnte keine Verbindung aufbauen, alles andere kam vom Server
if "%ERGEBNIS%"=="255" goto warten

echo.
if "%ERGEBNIS%"=="0" (
    echo Fertig. Der neue User ist angelegt.
) else (
    echo Der User wurde nicht angelegt. Die Meldung steht weiter oben.
)
pause
exit /b %ERGEBNIS%

:: Server nicht erreichbar: warten und erneut versuchen
:warten
echo Server ist noch nicht erreichbar.
echo Warte 3 Minuten bis zum naechsten Versuch...
timeout /t 180 /nobreak >nul
goto loop
