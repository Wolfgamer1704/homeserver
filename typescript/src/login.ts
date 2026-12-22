/** Login-Seite: schickt Benutzername und Passwort an python/login.py */
import { getElement } from "./dom.js";

/** Daten, die an /api/login geschickt werden. */
interface LoginRequest {
    profilename: string;
    password: string;
}

getElement<HTMLFormElement>("login_form").addEventListener("submit", login);

/** Schickt die Login-Daten ab und öffnet bei Erfolg die Home-Seite. */
async function login(event: SubmitEvent): Promise<void> {
    // Verhindert, dass der Browser die Seite neu lädt
    event.preventDefault();
    const body: LoginRequest = {
        profilename: getElement<HTMLInputElement>("login_username").value,
        password: getElement<HTMLInputElement>("login_password").value,
    };
    const response = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });

    if (response.ok) {
        localStorage.setItem("user", getElement<HTMLInputElement>("login_username").value);
        window.location.href = "/home";
    } else {
        getElement<HTMLParagraphElement>("message").textContent = "Login fehlgeschlagen";
    }
}
