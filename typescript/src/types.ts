/** Data shapes exchanged with the server (the names match the JSON of python/messenger.py). */

/** What a chat does when it reaches the size limit. */
export type FullPolicy = "lock" | "cleanup";

/** A chat as shown in the chat list. */
export interface ChatSummary {
    id: number;
    number: number;
    partner: string;
    encrypted: boolean;
    salt: string | null;
    full_policy: FullPolicy;
    destroyed: boolean;
    used_bytes: number;
    max_bytes: number;
    cleanup_target_bytes: number;
    warn: boolean;
    locked: boolean;
}

/** One line of a chat. Text messages have `text`, shared files have the file_* fields. */
export interface ChatMessage {
    time: string;
    sender: string;
    kind: "m" | "f";
    text?: string;
    file_id?: string;
    file_name?: string;
    available?: boolean;
}

export interface MessagesResponse {
    messages: ChatMessage[];
    chat: ChatSummary;
}

export interface SendResponse {
    message: ChatMessage;
    chat: ChatSummary;
}

/** Body of POST /api/chats. salt and verifier are only set for a chat with password. */
export interface NewChatRequest {
    partner: string;
    full_policy: FullPolicy;
    salt?: string;
    verifier?: string;
}

/**
 * Body of POST /api/chats/<id>/password. `salt` and `verifier` belong to the new password,
 * `messages` holds every message text encrypted again with the new key.
 * `current_verifier` proves the old password and is left out for a chat without password.
 */
export interface ChangePasswordRequest {
    current_verifier?: string;
    salt: string;
    verifier: string;
    messages: { time: string; payload: string }[];
}

/** Body of an error answer. The last two fields only come with a wrong password. */
export interface ErrorBody {
    error?: string;
    failed_attempts?: number;
    rejections_left?: number;
    last_chance?: boolean;
}
