/** The list of chats below the "Neuer Chat" button. */
import { getElement } from "./dom.js";
import type { ChatSummary } from "./types.js";

/** Short note under the name of a chat, empty for a normal plain text chat. */
function noteFor(chat: ChatSummary): string {
    if (chat.destroyed) return "zerstört";
    if (chat.locked) return "voll, gesperrt";
    return chat.encrypted ? "mit Passwort" : "";
}

/**
 * Draws all chats. The chat with `activeId` is highlighted, a click calls `onSelect`
 * and a right click calls `onContextMenu` with the position of the mouse.
 */
export function renderChatList(
    chats: ChatSummary[],
    activeId: number | null,
    onSelect: (chat: ChatSummary) => void,
    onContextMenu: (chat: ChatSummary, x: number, y: number) => void,
): void {
    const list = getElement<HTMLUListElement>("chatList");
    list.replaceChildren(
        ...chats.map((chat) => {
            const item = document.createElement("li");
            item.classList.toggle("active", chat.id === activeId);
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = `${chat.partner} (Chat ${chat.number})`;
            const note = noteFor(chat);
            if (note !== "") {
                const small = document.createElement("span");
                small.className = "chat-note";
                small.textContent = ` ${note}`;
                button.append(small);
            }
            button.addEventListener("click", () => onSelect(chat));
            item.addEventListener("contextmenu", (event: MouseEvent) => {
                event.preventDefault(); // no menu of the browser
                onContextMenu(chat, event.clientX, event.clientY);
            });
            item.append(button);
            return item;
        }),
    );
}
