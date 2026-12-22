"""Hilfsfunktionen, die mehrere Dateien brauchen."""
from urllib.parse import quote
from python import database

# So lange wartet die App höchstens auf eine Verbindung zur Datenbank
CONNECT_TIMEOUT_SECONDS = 5

def get_url() -> str:
    """Baut die Verbindungs-URL für PostgreSQL zusammen."""
    # Sonderzeichen im Passwort würden sonst die URL zerstören
    password = quote(database.DB_PASSWORD, safe="")
    # connect_timeout: ohne Angabe wartet die App endlos, wenn die Datenbank nicht antwortet (z. B. falscher Port)
    return (
        f"postgresql://{database.DB_USER}:{password}@{database.DB_HOST}:{database.DB_PORT}/{database.DB_NAME}"
        f"?connect_timeout={CONNECT_TIMEOUT_SECONDS}"
    )
