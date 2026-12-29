/** Page /disks: every data disk can be mounted and ejected on its own. */
import { getElement } from "./dom.js";
import { systemAction } from "./system.js";

interface Volume {
    uuid: string;
    path: string;
    label: string;
    fstype: string;
    size: number;
    mountpoint: string | null;
}

const message = getElement("message");

function diskRow(volume: Volume): HTMLElement {
    const row = document.createElement("div");
    row.className = "disk";
    const text = document.createElement("div");
    const size = `${(volume.size / 1e9).toFixed(0)} GB`;
    text.textContent = `${volume.label || volume.path} · ${size} · ${volume.fstype} · `
        + (volume.mountpoint ? `eingebunden in ${volume.mountpoint}` : "nicht eingebunden");
    const button = document.createElement("button");
    button.textContent = volume.mountpoint ? "Auswerfen" : "Einbinden";
    button.addEventListener("click", async () => {
        const eject = volume.mountpoint !== null;
        button.disabled = true;
        message.textContent = eject ? "Wird ausgeworfen ..." : "Wird eingebunden ...";
        try {
            const done = await systemAction(eject ? "disks/eject" : "disks/mount", { uuid: volume.uuid });
            await load();
            message.textContent = done && eject ? "Du kannst die Festplatte jetzt abziehen." : "";
        } catch (error) {
            message.textContent = (error as Error).message;
            button.disabled = false;
        }
    });
    row.append(text, button);
    return row;
}

async function load(): Promise<void> {
    const response = await fetch("/api/system/disks");
    const data = await response.json().catch(() => ({ error: `Fehler ${response.status}` }));
    if (!response.ok) {
        message.textContent = data.error;
        return;
    }
    const volumes = data.volumes as Volume[];
    getElement("disks").replaceChildren(...volumes.map(diskRow));
    message.textContent = volumes.length === 0 ? "Keine Datenfestplatte angeschlossen." : "";
}

getElement("reload").addEventListener("click", load);
load();
