/** The menu that opens with a right click on a chat: change the password or delete the chat. */
import { getElement } from "./dom.js";
import type { ChatSummary } from "./types.js";

/** What the two menu entries do. */
export interface ChatMenuHandlers {
    changePassword: (chat: ChatSummary) => void;
    deleteChat: (chat: ChatSummary) => void;
}

/** Connects the menu to its elements. Returns the function that shows it at a mouse position. */
export function setupChatMenu(handlers: ChatMenuHandlers): (chat: ChatSummary, x: number, y: number) => void {
    const menu = getElement<HTMLUListElement>("chatMenu");
    const changeButton = getElement<HTMLButtonElement>("menuChangePassword");
    const deleteButton = getElement<HTMLButtonElement>("menuDeleteChat");
    let target: ChatSummary | null = null;

    function hide(): void {
        menu.hidden = true;
        target = null;
    }

    /** Runs the action for the chat the menu was opened on, then closes the menu. */
    function choose(action: (chat: ChatSummary) => void): void {
        const chat = target;
        hide();
        if (chat !== null) action(chat);
    }

    changeButton.addEventListener("click", () => choose(handlers.changePassword));
    deleteButton.addEventListener("click", () => choose(handlers.deleteChat));

    // Any other click, Escape, scrolling or a right click somewhere else closes the menu.
    // The right click listener runs first (capture), so it cannot close the menu that is just being opened.
    document.addEventListener("click", hide);
    document.addEventListener("contextmenu", hide, true);
    document.addEventListener("keydown", (event: KeyboardEvent) => {
        if (event.key === "Escape") hide();
    });
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);

    return function show(chat: ChatSummary, x: number, y: number): void {
        target = chat;
        // A chat that was destroyed has no password any more
        changeButton.disabled = chat.destroyed;
        menu.hidden = false;
        // Keep the menu inside the window
        menu.style.left = `${Math.max(0, Math.min(x, window.innerWidth - menu.offsetWidth))}px`;
        menu.style.top = `${Math.max(0, Math.min(y, window.innerHeight - menu.offsetHeight))}px`;
    };
}
