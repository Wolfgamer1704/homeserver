# Baut das Image der Web-App (Dienst "app" in compose.yaml).
FROM python:3.13-slim

# Keine .pyc-Dateien, Ausgaben sofort im Log, Importe ab /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Abhängigkeiten zuerst, damit der Build-Cache bei Code-Änderungen greift
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Programmcode und Webseiten
COPY python/ ./python/
COPY html/ ./html/

# Nicht als root laufen
RUN useradd --system --no-create-home appuser
USER appuser

EXPOSE 5000

# Docker prüft regelmäßig, ob die Login-Seite antwortet
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/', timeout=3)" || exit 1

# Startet die App mit dem Webserver waitress
CMD ["python", "-m", "waitress", "--listen=0.0.0.0:5000", "python.login:app"]
