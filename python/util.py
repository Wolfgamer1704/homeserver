from urllib.parse import quote
from python import database

def get_url() -> str:
    """Baut die Verbindungs-URL für PostgreSQL zusammen."""
    password = quote(database.DB_PASSWORD, safe="")
    return f"postgresql://{database.DB_USER}:{password}@{database.DB_HOST}:{database.DB_PORT}/{database.DB_NAME}"