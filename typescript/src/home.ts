/** Home-Seite nach dem Login: Profil anzeigen und Passwort ändern. */
import { getElement } from "./dom.js";
import { setupPermissionMenu } from "./permissions.js";
import { setupPowerButtons } from "./power.js";

/** Antwort von /api/profile_settings. */
interface ProfileSettings {
    vorname: string;
    nachname: string;
    profilename: string;
}

/** Daten, die an /api/change_password geschickt werden. */
interface ChangePasswordRequest {
    password: string;
    new_password: string;
    repeat_password: string;
}

// Buttons der Seite und des Profil-Dialogs
const buttons = {
    profileSettings: getElement<HTMLButtonElement>("profile_settings"),
    profilePasswordChange: getElement<HTMLButtonElement>("profilePasswordChange"),
    profileClose: getElement<HTMLButtonElement>("profileClose"),
    changePasswordCancel: getElement<HTMLButtonElement>("changePasswordCancel"),
};

// Dialoge, die geöffnet werden können
const templates = {
    profileSettings: getElement<HTMLDialogElement>("templateProfileSettings"),
};

// Alle Elemente des Passwort-Dialogs
const changePasswordHandeler = {
    template: getElement<HTMLDialogElement>("templateChangePassword"),
    current: getElement<HTMLInputElement>("changePasswordCurrent"),
    new: getElement<HTMLInputElement>("changePasswordNew"),
    repeat: getElement<HTMLInputElement>("changePasswordConfirm"),
    save: getElement<HTMLButtonElement>("changePasswordSave"),
    cancel: getElement<HTMLButtonElement>("changePasswordCancel"),
};

// Klicks mit den passenden Aktionen verbinden
buttons.profileSettings.addEventListener("click", showProfileSettings);
buttons.profilePasswordChange.addEventListener("click", () => changePasswordHandeler.template.showModal());
buttons.profileClose.addEventListener("click", () => templates.profileSettings.close());
changePasswordHandeler.cancel.addEventListener("click", () => changePasswordHandeler.template.close());

/** Holt die Profildaten vom Server, bei einem Fehler null. */
async function getProfileSettings(): Promise<ProfileSettings | null> {
    const response = await fetch("/api/profile_settings");
    if (!response.ok) {
        console.log(await response.json());
        return null;
    }
    const data: ProfileSettings = await response.json();
    return data;
}

/** Füllt den Profil-Dialog mit den Daten und öffnet ihn. */
async function showProfileSettings(): Promise<void> {
    const data = await getProfileSettings();
    if (data == null) return;
    const profile_settings = {
        dialog: templates.profileSettings,
        firstName: getElement<HTMLInputElement>("profileFirstName"),
        lastName: getElement<HTMLInputElement>("profileLastName"),
        profilename: getElement<HTMLInputElement>("profileName"),
    };

    profile_settings.firstName.value = data.vorname;
    profile_settings.lastName.value = data.nachname;
    profile_settings.profilename.value = data.profilename;
    if (!profile_settings.dialog.open) profile_settings.dialog.showModal();
}

// Prüft die Eingaben und schickt das neue Passwort an python/home.py
changePasswordHandeler.save.addEventListener("click", async (e: MouseEvent) => {
    e.preventDefault();
    if (
        changePasswordHandeler.current.value == "" ||
        changePasswordHandeler.new.value == "" ||
        changePasswordHandeler.new.value != changePasswordHandeler.repeat.value
    ) {
        alert("Ungültige Eingabe");
        return;
    }
    const body: ChangePasswordRequest = {
        password: changePasswordHandeler.current.value,
        new_password: changePasswordHandeler.new.value,
        repeat_password: changePasswordHandeler.repeat.value,
    };
    const response = await fetch("/api/change_password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });

    if (!response.ok) {
        console.error("Response war nicht ok: " + response.statusText);
        console.error(response.status);
        alert("Ungültige Eingabe");
        return;
    } else {
        alert("Passwort wurde geändert");
    }
});

/** Answer of /api/links. */
interface ServiceLinks {
    /** The icons the user may use. */
    services: string[];
    /** Admins may change the rights with a right click. */
    admin: boolean;
    /** Addresses of the external services, an empty text means: not configured yet. */
    links: Record<string, string>;
}

/** Sends the user to the address, or tells them that the address is not set in the .env file yet. */
function connectService(anchor: HTMLAnchorElement, url: string): void {
    if (url === "") {
        anchor.addEventListener("click", (event: MouseEvent) => {
            event.preventDefault();
            alert("Der Link ist noch nicht eingestellt");
        });
        return;
    }
    anchor.href = url;
}

/** Shows the allowed icons, connects their addresses and, for admins, the right click menu. */
async function setupServiceLinks(): Promise<void> {
    const response = await fetch("/api/links");
    if (!response.ok) return;
    const data: ServiceLinks = await response.json();
    const icons = new Map<string, HTMLAnchorElement>();
    for (const icon of document.querySelectorAll<HTMLAnchorElement>("#services .service")) {
        const service = icon.dataset.service!;
        if (!data.services.includes(service)) continue;
        const url = data.links[service];
        if (url !== undefined) connectService(icon, url);
        icon.hidden = false;
        icons.set(service, icon);
    }
    if (data.admin) setupPermissionMenu(icons);
}

setupPowerButtons();
setupServiceLinks();
