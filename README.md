<!-- Anleitung zur Installation -->
# homeserver

## Install
Zu beginn installiere mit pip:
argon2-cffi          25.1.0
argon2-cffi-bindings 26.2.0
blinker              1.9.0
certifi              2026.11.20
cffi                 2.1.1
charset-normalizer   3.5.3
click                8.5.1
Deprecated           3.0.1
Flask                3.1.3
flask-cors           6.0.5
Flask-Limiter        4.1.1
idna                 3.21
itsdangerous         2.2.0
Jinja2               3.1.6
limits               5.8.0
MarkupSafe           3.0.4
ordered-set          4.1.0
packaging            26.4
pip                  26.2.2
psycopg              3.3.9
psycopg-binary       3.3.9
pycparser            3.12
python-dotenv        1.2.4
requests             2.34.2
setuptools           84.2.1
typing_extensions    4.16.0
tzdata               2026.6
urllib3              2.8.0
waitress             3.0.2
Werkzeug             3.1.9
wrapt                2.5.2

## Frontend (TypeScript)
Der Quellcode liegt in `typescript/src`. Kompilieren nach `html/js`:
`npm --prefix typescript install` (einmalig), dann `npm --prefix typescript run build`.
Im Docker-Image passiert das automatisch.

## Datenbank-Migrationen (Alembic)
Beim Start des Containers laufen alle offenen Migrationen automatisch (`python -m python.migrate`).
Neue Migration anlegen: Datei in `migrations/versions` ergänzen (nächste Nummer, `down_revision` auf die vorherige setzen).
Lokale Test-Datenbank (Docker Desktop): `db_lokal.bat`, danach `start.bat`.

## Messenger und Icons
- Chat-Ordner liegen im Docker-Volume `messenger` (lokal: `messenger_data`), pro Chat `Ersteller_Empfänger_Nummer` mit `chat.txt`.
- Filebrowser und Jellyfin: Links in der `.env` eintragen (`FILEBROWSER_URL`, `JELLYFIN_URL`, siehe `.env.example`).
  Die 100 GB pro Benutzer richtest du im Filebrowser selbst ein.
- Tests: `pip install -r requirements-dev.txt`, dann `python -m pytest` (braucht eine laufende Test-Datenbank wie in `db_lokal.bat`).
  `tests/e2e_messenger.mjs` prüft Verschlüsselung und Datei-Teilen gegen einen laufenden Server.

## YouTube-Download
- Seite `/youtube`, Dienst `downloader` in `compose.yaml`; lädt als MKV nach `/mnt/daten/filme` bzw. `serien`.
- Braucht `SECRET_KEY` in der `.env` und die eingebundene Festplatte. Ohne Docker (start.bat) läuft der Dienst nicht.
- Funktioniert YouTube nicht mehr: `docker compose build --no-cache downloader app`, dann `docker compose up -d`.

## Rechte pro Benutzer
- `ADMIN_USERS` (Standard `admin,Nico`): Rechtsklick auf ein Icon der Home-Seite legt fest, wer es benutzen darf.
- Ohne Einstellung sind nur Filebrowser und Jellyfin erlaubt.
- Messenger und YouTube sperrt auch der Server. Bei Filebrowser, Jellyfin und MakeMKV wird nur das Icon samt Link ausgeblendet.

## Altersbeschränkte Videos
- Nur für `ADMIN_USERS`: `/home/serveradmin/docker/youtube-cookies/cookies.txt` auf dem Server (Netscape-Format, `chmod 600`).
- Die Datei ist so viel wert wie ein Login: nie ins Repo. Das Konto kann von YouTube gesperrt werden.
- Admins laden die Datei auf der Seite `/youtube` über „cookies.txt hochladen“ hoch.
- Von YouTube erneuerte Cookies schreibt der Dienst in die Datei zurück, der Ordner muss dem Benutzer 1000 gehören.
- Ein abgelaufenes Cookie ersetzt du durch einen neuen Export, ein Neustart ist nicht nötig.

## Festplatten, Ausschalten, Hochfahren
- Braucht den Hilfsdienst auf dem Server: `sudo bash agent/install.sh`. Nach Änderungen an `agent/` erneut ausführen.
- Rechte wie bei den anderen Icons per Rechtsklick; Standard: nur `ADMIN_USERS`.
- Festplatten ohne Eintrag in `/etc/fstab` werden unter `/mnt/<Name>` eingebunden. Die Systemplatte wird nie angezeigt.
