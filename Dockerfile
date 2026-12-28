# Baut das Image der Web-App (Dienst "app" in compose.yaml).

# Stufe 1: TypeScript-Frontend nach JavaScript kompilieren (Ergebnis: /build/html/js)
FROM node:22-alpine AS frontend
WORKDIR /build/typescript
COPY typescript/package.json typescript/package-lock.json ./
RUN npm ci
COPY typescript/ ./
RUN npm run build

# Stufe 2: die eigentliche App
FROM python:3.13-slim

# Keine .pyc-Dateien, Ausgaben sofort im Log, Importe ab /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# ffmpeg fügt beim YouTube-Download Bild und Tonspuren zur MKV zusammen
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

# Abhängigkeiten zuerst, damit der Build-Cache bei Code-Änderungen greift
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Programmcode, Migrationen und Webseiten
COPY python/ ./python/
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY html/ ./html/
# Das kompilierte Frontend aus Stufe 1
COPY --from=frontend /build/html/js ./html/js

# Nicht als root laufen
RUN useradd --system --no-create-home appuser
# Ordner der Chats (Docker-Volume "messenger"); gehört dem App-Benutzer, damit er dort schreiben darf
ENV MESSENGER_DIR=/data/messenger
# Arbeitsverzeichnis für den Dienst "downloader" (läuft als Benutzer 1000)
RUN mkdir -p /home/downloader && chown 1000:1000 /home/downloader
RUN mkdir -p /data/messenger && chown appuser /data/messenger
USER appuser

EXPOSE 5000

# Docker prüft regelmäßig, ob die Login-Seite antwortet
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/', timeout=3)" || exit 1

# Spielt zuerst alle offenen Datenbank-Migrationen ein, dann startet der Webserver waitress
CMD ["sh", "-c", "python -m python.migrate && exec python -m waitress --listen=0.0.0.0:5000 python.login:app"]
