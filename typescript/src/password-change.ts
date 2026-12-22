/** Changing the password of a chat. Runs in the browser: the server never sees a password or a plain text.
 *
 * Steps: prove the old password, read all messages, decrypt them with the old key, encrypt them with the key of
 * the new password and send them back together with the new salt and verifier. The server replaces all texts
 * in one step or none.
 */
import { ApiError, getMessages, setChatPassword, unlockChat } from "./api.js";
import { decryptText, deriveChatKeys, encryptText, generateSalt } from "./crypto.js";
import type { ChatKeys } from "./crypto.js";
import type { ChatSummary } from "./types.js";

/** How often the work is repeated when somebody writes to the chat while it is being encrypted again. */
const MAX_TRIES = 3;

/** The chat after the change and the key of the new password (to open the chat without asking again). */
export interface PasswordChangeResult {
    chat: ChatSummary;
    key: CryptoKey;
}

/**
 * Sets a new password. `currentPassword` is only used for a chat that has a password.
 * Throws ApiError 401 or 410 for a wrong current password (counted like when opening the chat).
 */
export async function changeChatPassword(
    chat: ChatSummary,
    currentPassword: string,
    newPassword: string,
    onProgress: (text: string) => void = () => undefined,
): Promise<PasswordChangeResult> {
    let oldKeys: ChatKeys | null = null;
    if (chat.encrypted && chat.salt !== null) {
        onProgress("Aktuelles Passwort wird geprüft ...");
        oldKeys = await deriveChatKeys(currentPassword, chat.salt);
        await unlockChat(chat.id, oldKeys.verifier);
    }
    onProgress("Neues Passwort wird vorbereitet ...");
    const salt = generateSalt();
    const newKeys = await deriveChatKeys(newPassword, salt);

    for (let attempt = 1; ; attempt++) {
        try {
            return await encryptAgainAndSend(chat, oldKeys, newKeys, salt, onProgress);
        } catch (error) {
            const chatChanged = error instanceof ApiError && error.status === 409;
            if (!chatChanged || attempt >= MAX_TRIES) throw error;
            // Somebody wrote to the chat meanwhile: read it again and start over
        }
    }
}

/** One try: read all messages, encrypt them again and let the server replace them. */
async function encryptAgainAndSend(
    chat: ChatSummary,
    oldKeys: ChatKeys | null,
    newKeys: ChatKeys,
    salt: string,
    onProgress: (text: string) => void,
): Promise<PasswordChangeResult> {
    onProgress("Nachrichten werden geladen ...");
    const { messages } = await getMessages(chat.id, null);
    const texts = messages.filter((message) => message.kind === "m");

    const converted: { time: string; payload: string }[] = [];
    for (const [index, message] of texts.entries()) {
        onProgress(`Nachricht ${index + 1} von ${texts.length} wird neu verschlüsselt ...`);
        const plain = oldKeys === null ? (message.text ?? "") : await decryptText(oldKeys.encryptionKey, message.text ?? "");
        if (plain === null) {
            throw new Error("Eine Nachricht lässt sich nicht entschlüsseln. Das Passwort wurde nicht geändert.");
        }
        converted.push({ time: message.time, payload: await encryptText(newKeys.encryptionKey, plain) });
    }

    onProgress("Neues Passwort wird gespeichert ...");
    const updated = await setChatPassword(chat.id, {
        ...(oldKeys === null ? {} : { current_verifier: oldKeys.verifier }),
        salt,
        verifier: newKeys.verifier,
        messages: converted,
    });
    return { chat: updated, key: newKeys.encryptionKey };
}
