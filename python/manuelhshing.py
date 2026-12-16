"""Hilfsskript: erzeugt von Hand den Argon2-Hash eines Passworts.

Aufruf: python python/manuelhshing.py
"""
from getpass import getpass
from argon2 import PasswordHasher

# Passwort unsichtbar abfragen und den Hash ausgeben
print(PasswordHasher().hash(getpass("Passwort: ")))
