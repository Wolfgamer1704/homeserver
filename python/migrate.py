"""Führt alle offenen Datenbank-Migrationen aus (alembic upgrade head).

Aufruf: python -m python.migrate
Im Container läuft das bei jedem Start vor der App (siehe Dockerfile). Bereits
angewendete Migrationen werden übersprungen, eine leere Datenbank wird komplett aufgebaut.
"""
from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    """Bringt die Datenbank auf den neuesten Stand."""
    config = Config(str(ROOT / "alembic.ini"))
    # Absoluter Pfad, damit es unabhängig vom aktuellen Ordner funktioniert
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    print("Datenbank ist auf dem neuesten Stand.")


if __name__ == "__main__":
    main()
