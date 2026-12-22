/** Dialog "Passwort ändern": current password once, new password twice (like the password of the account). */
import { ApiError } from "./api.js";
import { getElement } from "./dom.js";
import { changeChatPassword } from "./password-change.js";
import type { ChatSummary } from "./types.js";

/** Outcome of the dialog. After "changed" the new key can be used to open the chat without asking again. */
export type ChangePasswordOutcome =
    | { status: "changed"; chat: ChatSummary; key: CryptoKey }
    | { status: "cancelled" }
    | { status: "destroyed" };

/** Opens the dialog for a chat. A chat without password gets its first password (no current password asked). */
export function changePasswordWithDialog(chat: ChatSummary): Promise<ChangePasswordOutcome> {
    const dialog = getElement<HTMLDialogElement>("changePasswordDialog");
    const form = getElement<HTMLFormElement>("changePasswordForm");
    const currentLabel = getElement<HTMLLabelElement>("currentPasswordLabel");
    const current = getElement<HTMLInputElement>("currentPassword");
    const next = getElement<HTMLInputElement>("newPassword");
    const repeat = getElement<HTMLInputElement>("repeatPassword");
    const errorText = getElement<HTMLParagraphElement>("changePasswordError");
    const progress = getElement<HTMLParagraphElement>("changePasswordProgress");
    const submit = getElement<HTMLButtonElement>("changePasswordSubmit");
    const cancel = getElement<HTMLButtonElement>("changePasswordCancel");

    getElement<HTMLElement>("changePasswordTitle").textContent = chat.encrypted
        ? `Passwort ändern: Chat mit ${chat.partner}`
        : `Passwort setzen: Chat mit ${chat.partner}`;
    form.reset();
    currentLabel.hidden = !chat.encrypted;
    current.required = chat.encrypted;
    errorText.textContent = "";
    progress.textContent = "";

    return new Promise<ChangePasswordOutcome>((resolve) => {
        let busy = false;
        let finished = false;

        function setBusy(value: boolean): void {
            busy = value;
            submit.disabled = value;
            cancel.disabled = value;
        }

        function finish(outcome: ChangePasswordOutcome): void {
            finished = true;
            form.removeEventListener("submit", onSubmit);
            cancel.removeEventListener("click", onCancel);
            dialog.removeEventListener("close", onClose);
            dialog.removeEventListener("cancel", onEscape);
            dialog.close();
            resolve(outcome);
        }

        /** Checks the three fields. Returns the text of the problem, or null when everything is fine. */
        function problemWithInput(): string | null {
            if (chat.encrypted && current.value === "") return "Bitte das aktuelle Passwort eingeben";
            if (next.value === "") return "Das neue Passwort darf nicht leer sein";
            if (next.value !== repeat.value) return "Die neuen Passwörter sind nicht gleich";
            return null;
        }

        async function onSubmit(event: SubmitEvent): Promise<void> {
            event.preventDefault();
            const problem = problemWithInput();
            if (problem !== null) {
                errorText.textContent = problem;
                return;
            }
            errorText.textContent = "";
            setBusy(true);
            try {
                const result = await changeChatPassword(chat, current.value, next.value, (text) => {
                    progress.textContent = text;
                });
                finish({ status: "changed", chat: result.chat, key: result.key });
            } catch (error) {
                handleError(error);
            } finally {
                progress.textContent = "";
                setBusy(false);
            }
        }

        function handleError(error: unknown): void {
            if (error instanceof ApiError && error.status === 410) {
                alert("Das Passwort war zu oft falsch. Der Chat wurde zerstört.");
                finish({ status: "destroyed" });
                return;
            }
            if (error instanceof ApiError && error.status === 401) {
                const warning = error.body.last_chance ? " Der nächste Fehlversuch zerstört den Chat unwiderruflich!" : "";
                errorText.textContent = `Das aktuelle Passwort ist falsch (Fehlversuch ${error.body.failed_attempts ?? "?"}).${warning}`;
                current.value = "";
                current.focus();
                return;
            }
            errorText.textContent = error instanceof Error ? error.message : "Das Passwort konnte nicht geändert werden";
        }

        function onCancel(): void {
            finish({ status: "cancelled" });
        }

        /** Escape must not close the dialog while the messages are being encrypted again. */
        function onEscape(event: Event): void {
            if (busy) event.preventDefault();
        }

        function onClose(): void {
            if (!finished) finish({ status: "cancelled" });
        }

        form.addEventListener("submit", onSubmit);
        cancel.addEventListener("click", onCancel);
        dialog.addEventListener("close", onClose);
        dialog.addEventListener("cancel", onEscape);
        dialog.showModal();
    });
}
