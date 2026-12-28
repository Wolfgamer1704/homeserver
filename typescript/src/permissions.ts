/** Right click on an icon (admins only): choose which users may use it. */
import { getElement } from "./dom.js";

interface UserRight {
    name: string;
    allowed: boolean;
    admin: boolean;
}

/** Sends the request, throws an Error with the message of the server. */
async function request<T>(url: string, body?: unknown): Promise<T> {
    const response = await fetch(url, body === undefined ? undefined : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error ?? `Fehler ${response.status}`);
    return data as T;
}

function userRow(service: string, user: UserRight): HTMLLabelElement {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = user.allowed;
    box.disabled = user.admin;
    box.addEventListener("change", async () => {
        try {
            await request(`/api/permissions/${service}`, { username: user.name, allowed: box.checked });
        } catch (error) {
            box.checked = !box.checked;
            alert((error as Error).message);
        }
    });
    label.append(box, ` ${user.name}${user.admin ? " (immer erlaubt)" : ""}`);
    return label;
}

async function showPermissions(service: string, title: string): Promise<void> {
    const dialog = getElement<HTMLDialogElement>("permissionDialog");
    try {
        const data = await request<{ users: UserRight[] }>(`/api/permissions/${service}`);
        getElement("permissionTitle").textContent = `Wer darf ${title} benutzen?`;
        getElement("permissionUsers").replaceChildren(...data.users.map((user) => userRow(service, user)));
        if (!dialog.open) dialog.showModal();
    } catch (error) {
        alert((error as Error).message);
    }
}

/** Connects the right click (long press on Android) of every icon with the dialog. */
export function setupPermissionMenu(icons: Map<string, HTMLAnchorElement>): void {
    getElement("permissionClose").addEventListener("click", () => getElement<HTMLDialogElement>("permissionDialog").close());
    for (const [service, icon] of icons) {
        icon.addEventListener("contextmenu", (event: MouseEvent) => {
            event.preventDefault();
            void showPermissions(service, icon.querySelector("span")?.textContent ?? service);
        });
    }
}
