"""Zugangsdaten für die PostgreSQL-Datenbank, gelesen aus Umgebungsvariablen."""
import os
from dotenv import load_dotenv

# Liest die .env ein (ohne Docker); im Container kommen die Werte aus compose.yaml
load_dotenv()
DB_USER = os.environ.get("DB_USER", "homeserver_login_user")
# Pflichtwert: ohne dieses Passwort startet die App nicht
DB_PASSWORD = os.environ["homeserver_login_password"]
# Im Container "db" (Name des Dienstes), sonst der eigene Rechner
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "homeserver_dev_login")
