/** Dialog for a new chat: choose a person, optionally set a password and the rule for a full chat. */
import { createChat, listUsers } from "./api.js";
import { deriveChatKeys, generateSalt } from "./crypto.js";
import { getElement } from "./dom.js";
import type { ChatSummary, FullPolicy, NewChatRequest } from "./types.js";

/** Called with the new chat and, for a chat with password, its key (so the creator need not type it again). */
export type ChatCreatedHandler = (chat: ChatSummary, key: CryptoKey | null) => void;

/** Connects the dialog to its elements. Returns the function that opens it. */
export function setupNewChatDialog(onCreated: ChatCreatedHandler): () => Promise<void> {
    const dialog = getElement<HTMLDialogElement>("newChatDialog");
    const form = getElement<HTMLFormElement>("newChatForm");
    const search = getElement<HTMLInputElement>("userSearch");
    const userList = getElement<HTMLUListElement>("userList");
    const selectedLabel = getElement<HTMLElement>("selectedUser");
    const password = getElement<HTMLInputElement>("chatPassword");
    const errorText = getElement<HTMLParagraphElement>("newChatError");
    const createButton = getElement<HTMLButtonElement>("createChatButton");

    let users: string[] = [];
    let selectedUser: string | null = null;

    /** Shows the users that match the search text, the selected one is highlighted. */
    function renderUsers(): void {
        const filter = search.value.trim().toLowerCase();
        userList.replaceChildren(
            ...users
                .filter((name) => name.toLowerCase().includes(filter))
                .map((name) => {
                    const item = document.createElement("li");
                    item.classList.toggle("selected", name === selectedUser);
                    const button = document.createElement("button");
                    button.type = "button";
                    button.textContent = name;
                    button.addEventListener("click", () => {
                        selectedUser = name;
                        selectedLabel.textContent = name;
                        renderUsers();
                    });
                    item.append(button);
                    return item;
                }),
        );
    }

    function chosenPolicy(): FullPolicy {
        const checked = form.querySelector<HTMLInputElement>('input[name="fullPolicy"]:checked');
        return checked?.value === "cleanup" ? "cleanup" : "lock";
    }

    /** Builds the request. With a password the browser creates the salt and derives the keys first. */
    async function buildRequest(partner: string): Promise<{ request: NewChatRequest; key: CryptoKey | null }> {
        const request: NewChatRequest = { partner, full_policy: chosenPolicy() };
        if (password.value === "") {
            return { request, key: null };
        }
        const salt = generateSalt();
        const keys = await deriveChatKeys(password.value, salt);
        return { request: { ...request, salt, verifier: keys.verifier }, key: keys.encryptionKey };
    }

    form.addEventListener("submit", async (event: SubmitEvent) => {
        event.preventDefault();
        if (selectedUser === null) {
            errorText.textContent = "Bitte eine Person auswählen";
            return;
        }
        createButton.disabled = true;
        errorText.textContent = "";
        try {
            const { request, key } = await buildRequest(selectedUser);
            const chat = await createChat(request);
            dialog.close();
            onCreated(chat, key);
        } catch (error) {
            errorText.textContent = error instanceof Error ? error.message : "Der Chat konnte nicht angelegt werden";
        } finally {
            createButton.disabled = false;
        }
    });
    getElement<HTMLButtonElement>("cancelNewChat").addEventListener("click", () => dialog.close());
    search.addEventListener("input", renderUsers);

    return async function open(): Promise<void> {
        form.reset();
        selectedUser = null;
        selectedLabel.textContent = "niemand";
        errorText.textContent = "";
        users = await listUsers();
        renderUsers();
        dialog.showModal();
    };
}
