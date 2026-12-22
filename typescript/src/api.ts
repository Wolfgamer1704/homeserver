/** Calls of the messenger API. Every function throws ApiError when the server answers with an error. */
import type {
    ChangePasswordRequest,
    ChatSummary,
    ErrorBody,
    MessagesResponse,
    NewChatRequest,
    SendResponse,
} from "./types.js";

/** An error answer of the server with its HTTP status. */
export class ApiError extends Error {
    constructor(
        readonly status: number,
        readonly body: ErrorBody,
    ) {
        super(body.error ?? `Fehler ${status}`);
    }
}

/** Sends the request and returns the answer as JSON. */
async function request<T>(url: string, init?: RequestInit): Promise<T> {
    const response = await fetch(url, init);
    const body: unknown = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new ApiError(response.status, body as ErrorBody);
    }
    return body as T;
}

function jsonRequest(method: string, body: unknown): RequestInit {
    return {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    };
}

/** Names of all users a chat can be started with. */
export async function listUsers(): Promise<string[]> {
    const data = await request<{ users: string[] }>("/api/users");
    return data.users;
}

export async function listChats(): Promise<ChatSummary[]> {
    const data = await request<{ chats: ChatSummary[] }>("/api/chats");
    return data.chats;
}

export function createChat(body: NewChatRequest): Promise<ChatSummary> {
    return request<ChatSummary>("/api/chats", jsonRequest("POST", body));
}

/** Checks the password verifier. Throws ApiError 401 (wrong password) or 410 (chat destroyed). */
export async function unlockChat(chatId: number, verifier: string): Promise<void> {
    await request<unknown>(`/api/chats/${chatId}/unlock`, jsonRequest("POST", { verifier }));
}

/** Messages that are newer than `after` (all messages when `after` is null). */
export function getMessages(chatId: number, after: string | null): Promise<MessagesResponse> {
    const query = after === null ? "" : `?after=${encodeURIComponent(after)}`;
    return request<MessagesResponse>(`/api/chats/${chatId}/messages${query}`);
}

/**
 * Sends a message. `payload` is the text, or the cipher text in a chat with password.
 * `salt` is the salt of the chat password the text was encrypted with (null without password).
 * The server refuses the message (409) if the password was changed in the meantime.
 */
export function sendMessage(chatId: number, payload: string, salt: string | null): Promise<SendResponse> {
    return request<SendResponse>(`/api/chats/${chatId}/messages`, jsonRequest("POST", { payload, salt }));
}

/** Deletes the chat with all messages and shared files for both users. */
export async function deleteChat(chatId: number): Promise<void> {
    await request<unknown>(`/api/chats/${chatId}`, { method: "DELETE" });
}

/** Sets a new chat password. Throws ApiError 401/410 (wrong current password) or 409 (chat changed meanwhile). */
export function setChatPassword(chatId: number, body: ChangePasswordRequest): Promise<ChatSummary> {
    return request<ChatSummary>(`/api/chats/${chatId}/password`, jsonRequest("POST", body));
}

export function uploadFile(chatId: number, file: File): Promise<SendResponse> {
    const form = new FormData();
    form.append("file", file);
    return request<SendResponse>(`/api/chats/${chatId}/files`, { method: "POST", body: form });
}

/** Downloads a shared file and hands it to the browser. Throws ApiError if the file is gone. */
export async function downloadFile(chatId: number, fileId: string, fileName: string): Promise<void> {
    const response = await fetch(`/api/chats/${chatId}/files/${fileId}`);
    if (!response.ok) {
        const body: unknown = await response.json().catch(() => ({}));
        throw new ApiError(response.status, body as ErrorBody);
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName;
    link.click();
    URL.revokeObjectURL(url);
}
