/** Messenger page: chat list on the left, open chat on the right. */
import { deleteChat, listChats } from "./api.js";
import { changePasswordWithDialog } from "./change-password-dialog.js";
import { setupChatMenu } from "./chat-menu.js";
import { renderChatList } from "./chat-list.js";
import { ChatPane } from "./chat-pane.js";
import { getElement } from "./dom.js";
import { setupNewChatDialog } from "./new-chat-dialog.js";
import type { ChatSummary } from "./types.js";
import { unlockWithDialog } from "./unlock-dialog.js";

/** How often the chat list is reloaded, so a chat started by someone else shows up. */
const CHAT_LIST_INTERVAL_MS = 10_000;

let chats: ChatSummary[] = [];
let activeChatId: number | null = null;

const chatPane = new ChatPane(() => {
    activeChatId = null;
    void refreshChatList();
});

const showChatMenu = setupChatMenu({
    changePassword: (chat) => void changePassword(chat),
    deleteChat: (chat) => void confirmAndDelete(chat),
});

const openNewChatDialog = setupNewChatDialog((chat, key) => {
    activeChatId = chat.id;
    chatPane.open(chat, key);
    void refreshChatList();
});

/** Reloads the chats from the server and draws the list. */
async function refreshChatList(): Promise<void> {
    try {
        chats = await listChats();
    } catch {
        return; // keep the old list, the next reload tries again
    }
    renderChatList(chats, activeChatId, selectChat, showChatMenu);
}

/** Opens a chat. A chat with password asks for the password first, every time. */
async function selectChat(chat: ChatSummary): Promise<void> {
    if (chat.id === activeChatId) return;
    if (chat.destroyed) {
        alert("Dieser Chat wurde zerstört.");
        return;
    }
    chatPane.close();
    activeChatId = null;
    renderChatList(chats, activeChatId, selectChat, showChatMenu);

    const result = await unlockWithDialog(chat);
    if (result.status === "unlocked") {
        activeChatId = chat.id;
        chatPane.open(chat, result.key);
    }
    await refreshChatList();
}

/** Asks first, then deletes the chat with all messages and files for both users. */
async function confirmAndDelete(chat: ChatSummary): Promise<void> {
    const question =
        `Den Chat mit ${chat.partner} (Chat ${chat.number}) wirklich löschen?\n` +
        "Alle Nachrichten und Dateien werden für beide Personen unwiderruflich gelöscht.";
    if (!confirm(question)) return;
    try {
        await deleteChat(chat.id);
    } catch (error) {
        alert(error instanceof Error ? error.message : "Der Chat konnte nicht gelöscht werden");
        return;
    }
    if (chat.id === activeChatId) {
        chatPane.close();
        activeChatId = null;
    }
    await refreshChatList();
}

/** Opens the password dialog. An open chat stays open with the new key, so nobody has to type it again. */
async function changePassword(chat: ChatSummary): Promise<void> {
    const wasOpen = chat.id === activeChatId;
    const outcome = await changePasswordWithDialog(chat);
    if (outcome.status === "changed" && wasOpen) {
        activeChatId = chat.id;
        chatPane.open(outcome.chat, outcome.key);
    }
    await refreshChatList();
}

getElement<HTMLButtonElement>("newChatButton").addEventListener("click", () => void openNewChatDialog());

void refreshChatList();
window.setInterval(() => void refreshChatList(), CHAT_LIST_INTERVAL_MS);
