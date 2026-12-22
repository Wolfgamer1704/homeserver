/** The right side of the messenger: the open chat with its messages, the input and the file button. */
import { ApiError, downloadFile, getMessages, sendMessage, uploadFile } from "./api.js";
import { decryptText, encryptText } from "./crypto.js";
import { getElement } from "./dom.js";
import type { ChatMessage, ChatSummary } from "./types.js";

/** How often the server is asked for new messages (polling). */
const POLL_INTERVAL_MS = 3000;
const BYTES_PER_MEBIBYTE = 1024 * 1024;

function toMebibytes(bytes: number): string {
    return (bytes / BYTES_PER_MEBIBYTE).toFixed(1);
}

/** Shows one chat at a time and keeps it up to date. */
export class ChatPane {
    private chat: ChatSummary | null = null;
    /** Encryption key of the open chat, null for a chat without password. It only lives in memory. */
    private key: CryptoKey | null = null;
    /** Time of the newest message shown so far; the next poll only asks for newer ones. */
    private lastTime: string | null = null;
    private timer: number | undefined;
    /** Salt of the password the open chat was unlocked with. Another salt on the server means: password changed. */
    private openedSalt: string | null = null;

    private readonly view = getElement<HTMLElement>("chatView");
    private readonly placeholder = getElement<HTMLElement>("chatPlaceholder");
    private readonly title = getElement<HTMLElement>("chatTitle");
    private readonly banner = getElement<HTMLElement>("chatBanner");
    private readonly list = getElement<HTMLUListElement>("messageList");
    private readonly form = getElement<HTMLFormElement>("messageForm");
    private readonly input = getElement<HTMLInputElement>("messageInput");
    private readonly sendButton = getElement<HTMLButtonElement>("sendButton");
    private readonly fileButton = getElement<HTMLButtonElement>("fileButton");
    private readonly fileInput = getElement<HTMLInputElement>("fileInput");

    /** `onChanged` is called when the chat list has to be reloaded (e.g. the chat was destroyed). */
    constructor(private readonly onChanged: () => void) {
        this.form.addEventListener("submit", (event: SubmitEvent) => {
            event.preventDefault();
            void this.send();
        });
        this.fileButton.addEventListener("click", () => this.fileInput.click());
        this.fileInput.addEventListener("change", () => void this.share());
    }

    /** Shows the chat and starts polling. The key is forgotten again in close(). */
    open(chat: ChatSummary, key: CryptoKey | null): void {
        this.close();
        this.chat = chat;
        this.key = key;
        this.openedSalt = chat.salt;
        this.lastTime = null;
        this.title.textContent = `Chat mit ${chat.partner}`;
        this.list.replaceChildren();
        this.placeholder.hidden = true;
        this.view.hidden = false;
        this.showStatus(chat);
        void this.poll();
    }

    /** Hides the chat, stops polling and forgets the key (the password is asked again on the next open). */
    close(): void {
        window.clearTimeout(this.timer);
        this.chat = null;
        this.key = null;
        this.view.hidden = true;
        this.placeholder.hidden = false;
    }

    // ---------- polling ----------

    /** Fetches new messages and plans the next poll. */
    private async poll(): Promise<void> {
        const chat = this.chat;
        if (chat === null) return;
        try {
            const answer = await getMessages(chat.id, this.lastTime);
            if (this.chat?.id !== chat.id) return; // another chat was opened meanwhile
            if (answer.chat.salt !== this.openedSalt) {
                this.stopBecausePasswordChanged();
                return;
            }
            await this.appendMessages(answer.messages);
            this.chat = answer.chat;
            this.showStatus(answer.chat);
        } catch (error) {
            if (this.handleError(error)) return;
        }
        this.timer = window.setTimeout(() => void this.poll(), POLL_INTERVAL_MS);
    }

    // ---------- sending ----------

    private async send(): Promise<void> {
        const chat = this.chat;
        const text = this.input.value;
        if (chat === null || text === "") return;
        this.sendButton.disabled = true;
        try {
            const payload = this.key === null ? text : await encryptText(this.key, text);
            await sendMessage(chat.id, payload, this.openedSalt);
            this.input.value = "";
            window.clearTimeout(this.timer);
            await this.poll();
        } catch (error) {
            this.handleError(error);
        } finally {
            this.sendButton.disabled = this.chat?.locked === true;
        }
    }

    private async share(): Promise<void> {
        const chat = this.chat;
        const file = this.fileInput.files?.[0];
        if (chat === null || file === undefined) return;
        this.fileButton.disabled = true;
        try {
            await uploadFile(chat.id, file);
            window.clearTimeout(this.timer);
            await this.poll();
        } catch (error) {
            this.handleError(error);
        } finally {
            this.fileInput.value = "";
            this.fileButton.disabled = this.chat?.locked === true;
        }
    }

    // ---------- showing ----------

    private async appendMessages(messages: ChatMessage[]): Promise<void> {
        if (this.chat === null) return;
        for (const message of messages) {
            // Two polls can overlap (timer and sending); a message is never shown twice
            if (this.lastTime !== null && message.time <= this.lastTime) continue;
            this.list.append(await this.buildItem(this.chat, message));
            this.lastTime = message.time;
        }
        if (messages.length > 0) {
            this.list.scrollTop = this.list.scrollHeight;
        }
    }

    /** One list entry: who wrote it and when, then the text or the link to the shared file. */
    private async buildItem(chat: ChatSummary, message: ChatMessage): Promise<HTMLLIElement> {
        const item = document.createElement("li");
        item.className = message.sender === chat.partner ? "message" : "message mine";

        const meta = document.createElement("span");
        meta.className = "meta";
        meta.textContent = `${message.sender}, ${new Date(message.time).toLocaleString("de-DE")}`;
        item.append(meta);

        if (message.kind === "f") {
            item.append(this.buildFileLink(chat, message));
        } else {
            item.append(await this.readableText(message.text ?? ""));
        }
        return item;
    }

    /** The text of a message; cipher text is decrypted here in the browser. */
    private async readableText(text: string): Promise<string> {
        if (this.key === null) return text;
        return (await decryptText(this.key, text)) ?? "[nicht entschlüsselbar]";
    }

    private buildFileLink(chat: ChatSummary, message: ChatMessage): HTMLElement {
        const name = message.file_name ?? "Datei";
        if (message.available !== true || message.file_id === undefined) {
            const gone = document.createElement("span");
            gone.textContent = `${name} (bereits heruntergeladen)`;
            return gone;
        }
        const fileId = message.file_id;
        const link = document.createElement("a");
        link.href = "#";
        link.textContent = `Datei: ${name}`;
        link.addEventListener("click", (event: MouseEvent) => {
            event.preventDefault();
            void this.download(chat.id, fileId, name, link, message.sender !== chat.partner);
        });
        return link;
    }

    /** The other user deletes the file by downloading it, so its link is replaced afterwards. */
    private async download(
        chatId: number,
        fileId: string,
        name: string,
        link: HTMLAnchorElement,
        ownFile: boolean,
    ): Promise<void> {
        try {
            await downloadFile(chatId, fileId, name);
            if (!ownFile) link.replaceWith(`${name} (heruntergeladen, vom Server gelöscht)`);
        } catch (error) {
            if (error instanceof ApiError && error.status === 404) {
                link.replaceWith(`${name} (bereits heruntergeladen)`);
            } else {
                this.handleError(error);
            }
        }
    }

    /** Warning from 80 MB, and the lock of a full chat. */
    private showStatus(chat: ChatSummary): void {
        const used = toMebibytes(chat.used_bytes);
        const max = toMebibytes(chat.max_bytes);
        this.banner.classList.remove("error");
        if (chat.locked) {
            this.setBanner(`Dieser Chat ist voll (${used} von ${max} MB) und gesperrt. Neue Nachrichten und Dateien sind nicht möglich.`, true);
        } else if (chat.warn) {
            const rule =
                chat.full_policy === "cleanup"
                    ? `Bei ${max} MB werden die ältesten Nachrichten und Dateien gelöscht, bis der Chat unter ${toMebibytes(chat.cleanup_target_bytes)} MB ist.`
                    : `Bei ${max} MB wird der Chat gesperrt.`;
            this.setBanner(`Achtung: Dieser Chat belegt ${used} von ${max} MB. ${rule}`, false);
        } else {
            this.banner.hidden = true;
        }
        const disabled = chat.locked;
        this.input.disabled = disabled;
        this.sendButton.disabled = disabled;
        this.fileButton.disabled = disabled;
    }

    private setBanner(text: string, isError: boolean): void {
        this.banner.textContent = text;
        this.banner.classList.toggle("error", isError);
        this.banner.hidden = false;
    }

    /** Another user changed the password: the key in memory is useless now, the chat must be opened again. */
    private stopBecausePasswordChanged(): void {
        window.clearTimeout(this.timer);
        this.setBanner("Das Passwort dieses Chats wurde geändert. Bitte den Chat neu öffnen.", true);
        this.input.disabled = true;
        this.sendButton.disabled = true;
        this.fileButton.disabled = true;
        this.onChanged();
    }

    /** Shows an error. Returns true when the chat cannot be used any more (polling must stop). */
    private handleError(error: unknown): boolean {
        if (error instanceof ApiError && error.status === 409) {
            this.stopBecausePasswordChanged();
            return true;
        }
        if (error instanceof ApiError && error.status === 404) {
            this.close();
            alert("Dieser Chat wurde gelöscht.");
            this.onChanged();
            return true;
        }
        if (error instanceof ApiError && error.status === 410) {
            this.close();
            alert("Dieser Chat wurde zerstört.");
            this.onChanged();
            return true;
        }
        if (error instanceof ApiError && error.status === 413) {
            this.setBanner("Der Chat ist voll. Das hat nicht mehr hineingepasst.", true);
            return false;
        }
        this.setBanner(error instanceof Error ? error.message : "Unbekannter Fehler", true);
        return false;
    }
}
