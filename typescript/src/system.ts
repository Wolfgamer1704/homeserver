/** Calls for disks, shutdown and startup (python/system_control.py). */

export interface Answer {
    error?: string;
    busy?: string[];
}

/** Sends the action; asks the user before it interrupts a running download or rip. */
export async function systemAction(path: string, body: Record<string, unknown> = {}): Promise<boolean> {
    const response = await fetch(`/api/system/${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data: Answer = await response.json().catch(() => ({ error: `Fehler ${response.status}` }));
    if (data.busy) {
        if (!confirm(`${data.busy.join("\n")}\n\nTrotzdem fortfahren und abbrechen?`)) return false;
        return systemAction(path, { ...body, force: true });
    }
    if (!response.ok) throw new Error(data.error ?? `Fehler ${response.status}`);
    return true;
}
