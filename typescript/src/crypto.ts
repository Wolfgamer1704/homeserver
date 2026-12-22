/** Encryption of chats with password. It runs only in the browser, the server never sees the password.
 *
 * From the password the browser derives two independent values:
 *   - the encryption key (AES-256-GCM) that never leaves the browser, and
 *   - the verifier that is sent to the server so that it can count wrong passwords.
 * The server stores only a hash of the verifier. It cannot compute the encryption key from it.
 */

/** Slow on purpose: every guess of a password costs this many rounds. */
const PBKDF2_ITERATIONS = 600_000;
const SALT_BYTES = 16;
const IV_BYTES = 12;
const ENCRYPTION_INFO = "homeserver-chat-encryption-v1";
const VERIFIER_INFO = "homeserver-chat-verifier-v1";

const encoder = new TextEncoder();
const decoder = new TextDecoder();

/** Both values derived from a chat password. */
export interface ChatKeys {
    encryptionKey: CryptoKey;
    /** base64, sent to the server to prove the password without revealing it */
    verifier: string;
}

export function bytesToBase64(bytes: Uint8Array): string {
    let binary = "";
    // In pieces, because one call with a very large array would overflow the call stack
    for (let start = 0; start < bytes.length; start += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
    }
    return btoa(binary);
}

export function base64ToBytes(text: string): Uint8Array<ArrayBuffer> {
    return Uint8Array.from(atob(text), (char) => char.charCodeAt(0));
}

/** A new random salt (base64). It is stored on the server and is not secret. */
export function generateSalt(): string {
    return bytesToBase64(crypto.getRandomValues(new Uint8Array(SALT_BYTES)));
}

/** Slow key derivation (PBKDF2), then HKDF splits the result into encryption key and verifier. */
export async function deriveChatKeys(password: string, saltBase64: string): Promise<ChatKeys> {
    const passwordKey = await crypto.subtle.importKey("raw", encoder.encode(password), "PBKDF2", false, [
        "deriveBits",
    ]);
    const master = await crypto.subtle.deriveBits(
        { name: "PBKDF2", hash: "SHA-256", salt: base64ToBytes(saltBase64), iterations: PBKDF2_ITERATIONS },
        passwordKey,
        256,
    );
    const hkdfKey = await crypto.subtle.importKey("raw", master, "HKDF", false, ["deriveKey", "deriveBits"]);
    const hkdf = (info: string): HkdfParams => ({
        name: "HKDF",
        hash: "SHA-256",
        salt: new Uint8Array(0),
        info: encoder.encode(info),
    });
    const encryptionKey = await crypto.subtle.deriveKey(
        hkdf(ENCRYPTION_INFO),
        hkdfKey,
        { name: "AES-GCM", length: 256 },
        false,
        ["encrypt", "decrypt"],
    );
    const verifier = await crypto.subtle.deriveBits(hkdf(VERIFIER_INFO), hkdfKey, 256);
    return { encryptionKey, verifier: bytesToBase64(new Uint8Array(verifier)) };
}

/** Encrypts a text. Result (base64): 12 random bytes (IV) followed by the cipher text with its check value. */
export async function encryptText(key: CryptoKey, plaintext: string): Promise<string> {
    const iv = crypto.getRandomValues(new Uint8Array(IV_BYTES));
    const cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, encoder.encode(plaintext));
    const result = new Uint8Array(IV_BYTES + cipher.byteLength);
    result.set(iv);
    result.set(new Uint8Array(cipher), IV_BYTES);
    return bytesToBase64(result);
}

/** Decrypts a text from encryptText, null if the key is wrong or the data was changed. */
export async function decryptText(key: CryptoKey, payload: string): Promise<string | null> {
    try {
        const bytes = base64ToBytes(payload);
        const plain = await crypto.subtle.decrypt(
            { name: "AES-GCM", iv: bytes.subarray(0, IV_BYTES) },
            key,
            bytes.subarray(IV_BYTES),
        );
        return decoder.decode(plain);
    } catch {
        return null;
    }
}
