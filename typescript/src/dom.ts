/** Hilfsfunktionen für den Zugriff auf Elemente der Seite. */

/**
 * Holt ein Element über seine id und wirft einen Fehler, wenn es fehlt.
 * Der Typ wird beim Aufruf angegeben, z. B. getElement<HTMLInputElement>("login_username").
 */
export function getElement<T extends HTMLElement>(id: string): T {
    const element = document.getElementById(id);
    if (element === null) {
        throw new Error(`Element mit der id "${id}" nicht gefunden`);
    }
    return element as T;
}
