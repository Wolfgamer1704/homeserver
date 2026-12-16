-- Legt die Tabelle mit den Benutzern an.
-- Wird nur beim allerersten Start (leeres Datenbank-Volume) ausgeführt.
-- ACHTUNG: Schema aus dem Code abgeleitet (login.py liest profilename, passwort, vorname, nachname).
-- Weicht deine echte Tabelle ab, ersetze diese Datei durch: pg_dump --schema-only
CREATE TABLE IF NOT EXISTS users (
    id          SERIAL PRIMARY KEY,
    profilename TEXT NOT NULL UNIQUE,
    passwort    TEXT NOT NULL, -- Argon2-Hash, nie Klartext
    vorname     TEXT,
    nachname    TEXT
);
