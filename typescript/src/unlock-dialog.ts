/** Asks for the password of a chat every time the chat is opened and checks it on the server. */
import { ApiError, unlockChat } from "./api.js";
import { deriveChatKeys } from "./crypto.js";
import { getElement } from "./dom.js";
import type { ChatSummary } from "./types.js";

/** Outcome of opening a chat. `key` is null for a chat without password. */
export type UnlockResult =
    | { status: "unlocked"; key: CryptoKey | null }
    | { status: "cancelled" }
    | { status: "destroyed" };

/** Opens the password dialog for a chat with password. A chat without password is unlocked at once. */
export function unlockWithDialog(chat: ChatSummary): Promise<UnlockResult> {
    if (!chat.encrypted || chat.salt === null) {
        return Promise.resolve({ status: "unlocked", key: null });
    }
    const salt = chat.salt;
    const dialog = getElement<HTMLDialogElement>("passwordDialog");
    const form = getElement<HTMLFormElement>("passwordForm");
    const input = getElement<HTMLInputElement>("passwordInput");
    const errorText = getElement<HTMLParagraphElement>("passwordError");
    const submit = getElement<HTMLButtonElement>("passwordSubmit");

    getElement<HTMLElement>("passwordTitle").textContent = `Passwort für den Chat mit ${chat.partner}`;
    form.reset();
    errorText.textContent = "";

    return new Promise<UnlockResult>((resolve) => {
        let finished = false;

        function finish(result: UnlockResult): void {
            finished = true;
            form.removeEventListener("submit", onSubmit);
            dialog.removeEventListener("close", onClose);
            getElement<HTMLButtonElement>("passwordCancel").removeEventListener("click", onCancel);
            dialog.close();
            resolve(result);
        }

        async function onSubmit(event: SubmitEvent): Promise<void> {
            event.preventDefault();
            submit.disabled = true;
            errorText.textContent = "";
            try {
                const keys = await deriveChatKeys(input.value, salt);
                await unlockChat(chat.id, keys.verifier);
                finish({ status: "unlocked", key: keys.encryptionKey });
            } catch (error) {
                handleError(error);
            } finally {
                submit.disabled = false;
            }
        }

        function handleError(error: unknown): void {
            if (!(error instanceof ApiError)) {
                errorText.textContent = "Der Chat konnte nicht geöffnet werden";
                return;
            }
            if (error.status === 410) {
                alert("Das Passwort war zu oft falsch. Der Chat wurde zerstört.");
                finish({ status: "destroyed" });
                return;
            }
            const warning = error.body.last_chance ? " Der nächste Fehlversuch zerstört den Chat unwiderruflich!" : "";
            errorText.textContent = `Falsches Passwort (Fehlversuch ${error.body.failed_attempts ?? "?"}).${warning}`;
            input.value = "";
            input.focus();
        }

        function onCancel(): void {
            finish({ status: "cancelled" });
        }

        // Escape closes the dialog without a click on "Abbrechen"
        function onClose(): void {
            if (!finished) finish({ status: "cancelled" });
        }

        form.addEventListener("submit", onSubmit);
        dialog.addEventListener("close", onClose);
        getElement<HTMLButtonElement>("passwordCancel").addEventListener("click", onCancel);
        dialog.showModal();
    });
}
