"""Legt einen neuen Benutzer in der Tabelle users an.

Aufruf im Container: python -m python.new_user
"""
import getpass
import sys

import psycopg
from argon2 import PasswordHasher
from psycopg.errors import UniqueViolation

from python import util

# Kuerzere Passwoerter werden abgelehnt
MIN_PASSWORT_LAENGE = 8


def frage(text: str) -> str:
    """Fragt einen Wert ab und bricht ab, wenn er leer ist."""
    wert = input(text).strip()
    if not wert:
        print("Die Eingabe darf nicht leer sein.")
        sys.exit(1)
    return wert


def frage_profilename() -> str:
    """Fragt den Benutzernamen ab. Ein Unterstrich ist nicht erlaubt (Chat-Ordner heissen Ersteller_Empfaenger_Nummer)."""
    profilename = frage("Benutzername: ")
    if "_" in profilename:
        print("Der Benutzername darf keinen Unterstrich enthalten.")
        sys.exit(1)
    return profilename


def frage_passwort() -> str:
    """Fragt das Passwort zweimal ab (Eingabe bleibt unsichtbar)."""
    passwort = getpass.getpass("Passwort: ")
    if len(passwort) < MIN_PASSWORT_LAENGE:
        print(f"Das Passwort braucht mindestens {MIN_PASSWORT_LAENGE} Zeichen.")
        sys.exit(1)
    if passwort != getpass.getpass("Passwort wiederholen: "):
        print("Die Passwoerter sind nicht gleich.")
        sys.exit(1)
    return passwort


def main() -> None:
    """Fragt alle Daten ab und speichert den neuen Benutzer."""
    profilename = frage_profilename()
    vorname = frage("Vorname: ")
    nachname = frage("Nachname: ")
    passwort = frage_passwort()

    # Nur der Hash kommt in die Datenbank, nie das Passwort selbst
    passwort_hash = PasswordHasher().hash(passwort)
    try:
        with psycopg.connect(util.get_url()) as connection:
            connection.execute(
                "INSERT INTO users (profilename, passwort, vorname, nachname) "
                "VALUES (%s, %s, %s, %s)",
                (profilename, passwort_hash, vorname, nachname),
            )
    # Der Benutzername muss eindeutig sein (UNIQUE in init.sql)
    except UniqueViolation:
        print(f"Den Benutzer '{profilename}' gibt es schon.")
        sys.exit(1)
    print(f"Benutzer '{profilename}' wurde angelegt.")


if __name__ == "__main__":
    main()
