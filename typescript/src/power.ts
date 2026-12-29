/** Icons "Ausschalten" and "Hochfahren" on the home page. */
import { getElement } from "./dom.js";
import { systemAction } from "./system.js";

function show(text: string): void {
    getElement("systemMessage").textContent = text;
}

async function shutdown(): Promise<void> {
    if (!confirm("Alle Festplatten auswerfen und den Server ausschalten?\n"
        + "Einschalten geht danach nur am Gerät.")) return;
    show("Server wird heruntergefahren ...");
    try {
        const done = await systemAction("shutdown");
        show(done ? "Der Server schaltet sich aus. Zieh die Platten erst ab, wenn er ganz aus ist." : "");
    } catch (error) {
        show((error as Error).message);
    }
}

/** Asks for the progress; the web app itself restarts while it is rebuilt. */
async function followStartup(): Promise<void> {
    try {
        const response = await fetch("/api/system/status");
        const data: { running: boolean; message: string } = await response.json();
        if (!response.ok) throw new Error();
        show(data.message);
        if (!data.running) return;
    } catch {
        show("Die Web-App startet neu ...");
    }
    window.setTimeout(followStartup, 3000);
}

async function startup(): Promise<void> {
    show("Startet ...");
    try {
        await systemAction("startup");
        await followStartup();
    } catch (error) {
        show((error as Error).message);
    }
}

export function setupPowerButtons(): void {
    for (const [id, run] of [["serviceShutdown", shutdown], ["serviceStartup", startup]] as const) {
        getElement(id).addEventListener("click", (event: MouseEvent) => {
            event.preventDefault();
            void run();
        });
    }
}
