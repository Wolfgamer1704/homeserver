// End-to-end check of the messenger against a running server (no browser needed).
// Run:  BASE_URL=http://127.0.0.1:5000 USER_A=anna PASS_A=... USER_B=ben PASS_B=... node tests/e2e_messenger.mjs
// Needs the compiled frontend (npm --prefix typescript run build) and two existing users.
import assert from "node:assert/strict";
import { deriveChatKeys, decryptText, encryptText, generateSalt } from "../html/js/crypto.js";
import { ApiError, deleteChat, getMessages, sendMessage } from "../html/js/api.js";
import { changeChatPassword } from "../html/js/password-change.js";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:5000";
// The original fetch: the browser code below gets a wrapper later, the test client itself must not use it
const nativeFetch = globalThis.fetch;

/** Minimal browser: keeps the session cookie between requests. */
class Browser {
    cookie = "";
    async call(method, path, body) {
        const headers = { Cookie: this.cookie };
        let payload;
        if (body instanceof FormData) payload = body;
        else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
        const response = await nativeFetch(BASE + path, { method, headers, body: payload });
        const setCookie = response.headers.getSetCookie?.() ?? [];
        if (setCookie.length) this.cookie = setCookie.map((c) => c.split(";")[0]).join("; ");
        return response;
    }
    async json(method, path, body) {
        const response = await this.call(method, path, body);
        return { status: response.status, data: await response.json().catch(() => ({})) };
    }
}

async function login(name, password) {
    const browser = new Browser();
    const answer = await browser.json("POST", "/api/login", { profilename: name, password });
    assert.equal(answer.status, 200, `login of ${name}`);
    return browser;
}

const anna = await login(process.env.USER_A, process.env.PASS_A);
const ben = await login(process.env.USER_B, process.env.PASS_B);
const log = (text) => console.log("ok -", text);

// 1. Anna creates a chat with password, exactly like the browser does it
const password = "correct horse battery staple";
const salt = generateSalt();
const annaKeys = await deriveChatKeys(password, salt);
const created = await anna.json("POST", "/api/chats", {
    partner: process.env.USER_B, full_policy: "cleanup", salt, verifier: annaKeys.verifier,
});
assert.equal(created.status, 201);
const chatId = created.data.id;
log(`chat ${chatId} created (folder ${process.env.USER_A}_${process.env.USER_B}_${created.data.number})`);

// 2. Anna sends an encrypted message, the server only ever gets cipher text
const secret = "Geheimer Text mit Umlauten äöü 🙂\nund Zeilenumbruch";
const sent = await anna.json("POST", `/api/chats/${chatId}/messages`, { payload: await encryptText(annaKeys.encryptionKey, secret), salt });
assert.equal(sent.status, 201);
assert.ok(!JSON.stringify(sent.data).includes("Geheimer"));
log("encrypted message accepted, server answer contains no plain text");

// 3. Ben sees the chat, enters the password, the server accepts his verifier, he decrypts the message
const chats = await ben.json("GET", "/api/chats");
const chat = chats.data.chats.find((c) => c.id === chatId);
assert.equal(chat.encrypted, true);
const benKeys = await deriveChatKeys(password, chat.salt);
assert.equal((await ben.json("POST", `/api/chats/${chatId}/unlock`, { verifier: benKeys.verifier })).status, 200);
const messages = (await ben.json("GET", `/api/chats/${chatId}/messages`)).data.messages;
assert.equal(await decryptText(benKeys.encryptionKey, messages[0].text), secret);
log("ben derived the same keys from the password and decrypted the message");

// 4. A wrong password cannot decrypt and is rejected by the server
const wrongKeys = await deriveChatKeys("wrong password", chat.salt);
assert.equal(await decryptText(wrongKeys.encryptionKey, messages[0].text), null);
const rejected = await ben.json("POST", `/api/chats/${chatId}/unlock`, { verifier: wrongKeys.verifier });
assert.equal(rejected.status, 401);
assert.equal(rejected.data.failed_attempts, 1);
log("wrong password: no decryption, server rejects (attempt 1)");

// 5. Shared file: the other user downloads it once, then it is gone
const form = new FormData();
form.append("file", new Blob(["Dateiinhalt"]), "Übersicht.txt");
const uploaded = await anna.json("POST", `/api/chats/${chatId}/files`, form);
assert.equal(uploaded.status, 201);
const fileId = uploaded.data.message.file_id;
const download = await ben.call("GET", `/api/chats/${chatId}/files/${fileId}`);
assert.equal(download.status, 200);
assert.equal(await download.text(), "Dateiinhalt");
assert.match(download.headers.get("content-disposition"), /attachment/);
assert.equal((await ben.call("GET", `/api/chats/${chatId}/files/${fileId}`)).status, 404);
log("file shared, downloaded by the other user once, then deleted on the server");

// 6. The compiled browser code (api.js, password-change.js) runs against the real server.
// It uses relative URLs, so fetch gets a wrapper that adds the server address and the cookie of the acting user.
let actingUser = anna;
const realFetch = nativeFetch;
globalThis.fetch = (path, init = {}) =>
    realFetch(BASE + path, { ...init, headers: { ...(init.headers ?? {}), Cookie: actingUser.cookie } });
const asUser = (user) => { actingUser = user; };

// 6a. Ben changes the password: current password once, then the new one. All texts are encrypted again.
const newPassword = "another long passphrase";
const steps = [];
asUser(ben);
const chatForBen = (await ben.json("GET", "/api/chats")).data.chats.find((c) => c.id === chatId);
const changed = await changeChatPassword(chatForBen, password, newPassword, (text) => steps.push(text));
assert.equal(changed.chat.encrypted, true);
assert.notEqual(changed.chat.salt, chatForBen.salt);
assert.ok(steps.length >= 3);
log("password changed in the browser code (" + steps.length + " progress steps)");

// 6b. Old password is dead, new password works for both, the old text is readable with the new key
const afterChange = (await anna.json("GET", "/api/chats")).data.chats.find((c) => c.id === chatId);
const newKeysAnna = await deriveChatKeys(newPassword, afterChange.salt);
assert.equal((await anna.json("POST", `/api/chats/${chatId}/unlock`, { verifier: newKeysAnna.verifier })).status, 200);
asUser(anna);
const reread = (await getMessages(chatId, null)).messages.filter((m) => m.kind === "m");
assert.equal(await decryptText(newKeysAnna.encryptionKey, reread[0].text), secret);
assert.equal(await decryptText(annaKeys.encryptionKey, reread[0].text), null);
log("new password works, old text is still readable, old key cannot read it any more");

// 6c. Anna still has the old key open: sending with the old salt is refused, with the new salt it works
await assert.rejects(sendMessage(chatId, await encryptText(annaKeys.encryptionKey, "late"), salt), (e) => e instanceof ApiError && e.status === 409);
await sendMessage(chatId, await encryptText(newKeysAnna.encryptionKey, "after change"), afterChange.salt);
log("a client with the old password is stopped (409), the new one can write");

// 6d. A wrong current password is counted by the server, the fourth one destroys the chat
asUser(ben);
let lastStatus = 0;
for (let i = 1; i <= 4; i++) {
    await assert.rejects(changeChatPassword(afterChange, "wrong " + i, "x", () => undefined),
        (e) => { lastStatus = e.status; return e instanceof ApiError; });
    assert.equal(lastStatus, i < 4 ? 401 : 410);
}
log("wrong current password: 3 x 401, the 4th one destroys the chat (410)");

// 6e. Delete: the second chat disappears for both users, the folder is removed
const second = await anna.json("POST", "/api/chats", { partner: process.env.USER_B, full_policy: "lock", salt: null, verifier: null });
assert.equal(second.status, 201);
await anna.json("POST", `/api/chats/${second.data.id}/messages`, { payload: "plain" });
asUser(ben);
await deleteChat(second.data.id);
for (const user of [anna, ben]) {
    assert.equal((await user.json("GET", "/api/chats")).data.chats.some((c) => c.id === second.data.id), false);
}
assert.equal((await anna.json("GET", `/api/chats/${second.data.id}/messages`)).status, 404);
log("chat deleted by the other user, gone for both");

console.log("ALL CHECKS PASSED");
