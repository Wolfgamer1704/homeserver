"""Tests of the messenger routes against a real PostgreSQL database (set the same variables as the app)."""
import base64
import io
import os

import psycopg
import pytest
from psycopg.errors import CheckViolation

from python import util
from python.chat_storage import ChatStorage
from python.config import ChatLimits
from python.login import app
from python.migrate import main as run_migrations
from python.messenger import service

SALT = base64.b64encode(bytes(range(16))).decode()
VERIFIER = base64.b64encode(bytes(range(32))).decode()
OTHER_VERIFIER = base64.b64encode(bytes(range(1, 33))).decode()
CIPHER = base64.b64encode(b"some cipher text bytes").decode()


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    run_migrations()


@pytest.fixture(autouse=True)
def clean_state():
    """Empty tables and chat folders, then three users."""
    with psycopg.connect(util.get_url()) as connection:
        connection.execute("TRUNCATE chats, users RESTART IDENTITY CASCADE")
        for name in ("anna", "ben", "carla"):
            connection.execute(
                "INSERT INTO users (profilename, passwort, vorname, nachname) VALUES (%s, 'x', %s, 'Test')",
                (name, name.title()),
            )
    root = service._storage._root
    for entry in root.iterdir():
        if entry.name != ".uploads":
            import shutil
            shutil.rmtree(entry, ignore_errors=True)


def client_of(username: str):
    """A browser that is logged in as the given user."""
    client = app.test_client()
    with client.session_transaction() as session:
        session["username"] = username
    return client


def create_chat(client, partner: str, **extra):
    body = {"partner": partner, "full_policy": "lock", **extra}
    return client.post("/api/chats", json=body)


def password_chat(creator, partner: str, policy: str = "lock") -> int:
    response = create_chat(creator, partner, full_policy=policy, salt=SALT, verifier=VERIFIER)
    assert response.status_code == 201
    return response.get_json()["id"]


def test_everything_needs_a_login():
    client = app.test_client()
    for method, url in (("get", "/api/users"), ("get", "/api/chats"), ("post", "/api/chats"),
                        ("get", "/api/chats/1/messages"), ("get", "/api/links")):
        assert getattr(client, method)(url).status_code == 401
    assert client.get("/messenger").status_code == 302


def test_user_list_does_not_contain_the_user_itself():
    assert client_of("anna").get("/api/users").get_json()["users"] == ["ben", "carla"]


def test_profile_names_with_underscore_are_refused_by_the_database():
    with pytest.raises(CheckViolation):
        with psycopg.connect(util.get_url()) as connection:
            connection.execute("INSERT INTO users (profilename, passwort) VALUES ('a_b', 'x')")


def test_chat_folders_are_named_creator_recipient_number_and_count_per_pair():
    anna, ben = client_of("anna"), client_of("ben")
    first = create_chat(anna, "ben").get_json()
    second = create_chat(ben, "anna").get_json()  # other direction, same pair
    third = create_chat(anna, "carla").get_json()  # other pair starts at 0
    assert (first["number"], second["number"], third["number"]) == (0, 1, 0)
    root = service._storage._root
    assert (root / "anna_ben_0" / "chat.txt").is_file()
    assert (root / "ben_anna_1" / "chat.txt").is_file()
    assert (root / "anna_carla_0" / "chat.txt").is_file()
    assert first["partner"] == "ben" and second["partner"] == "anna"


def test_invalid_chats_are_refused():
    anna = client_of("anna")
    assert create_chat(anna, "anna").status_code == 400
    assert create_chat(anna, "nobody").status_code == 400
    assert create_chat(anna, "ben", full_policy="delete everything").status_code == 400
    assert create_chat(anna, "ben", salt=SALT).status_code == 400
    assert create_chat(anna, "ben", salt="not base64!", verifier=VERIFIER).status_code == 400
    assert create_chat(anna, "ben", salt=SALT, verifier="short").status_code == 400
    assert anna.get("/api/chats").get_json()["chats"] == []


def test_a_chat_is_only_visible_to_its_two_users():
    chat_id = create_chat(client_of("anna"), "ben").get_json()["id"]
    assert [c["id"] for c in client_of("ben").get("/api/chats").get_json()["chats"]] == [chat_id]
    carla = client_of("carla")
    assert carla.get("/api/chats").get_json()["chats"] == []
    assert carla.get(f"/api/chats/{chat_id}/messages").status_code == 404
    assert carla.post(f"/api/chats/{chat_id}/messages", json={"payload": "hi"}).status_code == 404


def test_plain_text_messages_are_polled_with_the_after_time():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = create_chat(anna, "ben").get_json()["id"]
    first = anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "hello\nben"}).get_json()["message"]
    ben.post(f"/api/chats/{chat_id}/messages", json={"payload": "hi anna"})
    everything = ben.get(f"/api/chats/{chat_id}/messages").get_json()["messages"]
    assert [(m["sender"], m["text"]) for m in everything] == [("anna", "hello\nben"), ("ben", "hi anna")]
    newer = anna.get(f"/api/chats/{chat_id}/messages", query_string={"after": first["time"]}).get_json()["messages"]
    assert [m["text"] for m in newer] == ["hi anna"]
    assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": ""}).status_code == 400


def test_the_sender_is_taken_from_the_session_not_from_the_request():
    anna = client_of("anna")
    chat_id = create_chat(anna, "ben").get_json()["id"]
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "x", "sender": "ben"})
    assert anna.get(f"/api/chats/{chat_id}/messages").get_json()["messages"][0]["sender"] == "anna"


def test_a_password_chat_only_accepts_cipher_text_and_never_stores_the_password():
    anna = client_of("anna")
    chat_id = password_chat(anna, "ben")
    assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "plain text!", "salt": SALT}).status_code == 400
    assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT}).status_code == 201
    with psycopg.connect(util.get_url()) as connection:
        stored = connection.execute("SELECT verifier_hash FROM chats WHERE id = %s", (chat_id,)).fetchone()[0]
    assert stored.startswith("$argon2") and VERIFIER not in stored
    text = (service._storage._root / "anna_ben_0" / "chat.txt").read_text()
    assert CIPHER in text and "plain" not in text


def test_three_wrong_passwords_are_rejected_and_the_fourth_destroys_the_chat():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = password_chat(anna, "ben")
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT})
    folder = service._storage._root / "anna_ben_0"
    original = (folder / "chat.txt").read_bytes()

    answers = [ben.post(f"/api/chats/{chat_id}/unlock", json={"verifier": OTHER_VERIFIER}) for _ in range(3)]
    assert [a.status_code for a in answers] == [401, 401, 401]
    assert [a.get_json()["rejections_left"] for a in answers] == [2, 1, 0]
    assert [a.get_json()["last_chance"] for a in answers] == [False, False, True]
    assert (folder / "chat.txt").read_bytes() == original  # still intact

    fourth = ben.post(f"/api/chats/{chat_id}/unlock", json={"verifier": OTHER_VERIFIER})
    assert fourth.status_code == 410
    assert (folder / "chat.txt").read_bytes() != original
    assert len((folder / "chat.txt").read_bytes()) == len(original)
    # destroyed for both users, even with the right password
    for client in (anna, ben):
        assert client.post(f"/api/chats/{chat_id}/unlock", json={"verifier": VERIFIER}).status_code == 410
        assert client.get(f"/api/chats/{chat_id}/messages").status_code == 410
        assert client.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT}).status_code == 410
    assert anna.get("/api/chats").get_json()["chats"][0]["destroyed"] is True


def test_a_correct_password_resets_the_counter_and_counters_are_per_user():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = password_chat(anna, "ben")
    url = f"/api/chats/{chat_id}/unlock"
    for _ in range(3):
        assert ben.post(url, json={"verifier": OTHER_VERIFIER}).status_code == 401
    assert ben.post(url, json={"verifier": VERIFIER}).status_code == 200  # right one, just in time
    assert ben.post(url, json={"verifier": OTHER_VERIFIER}).get_json()["rejections_left"] == 2  # counter was reset
    assert anna.post(url, json={"verifier": OTHER_VERIFIER}).get_json()["rejections_left"] == 2  # own counter


def test_missing_or_wrong_typed_verifier_counts_as_a_wrong_password():
    chat_id = password_chat(client_of("anna"), "ben")
    ben = client_of("ben")
    assert ben.post(f"/api/chats/{chat_id}/unlock", json={}).status_code == 401
    assert ben.post(f"/api/chats/{chat_id}/unlock", json={"verifier": 123}).status_code == 401


def test_a_plain_text_chat_needs_no_password():
    chat_id = create_chat(client_of("anna"), "ben").get_json()["id"]
    assert client_of("ben").post(f"/api/chats/{chat_id}/unlock", json={}).status_code == 200


def test_shared_file_is_deleted_after_the_other_user_downloaded_it():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = create_chat(anna, "ben").get_json()["id"]
    upload = anna.post(f"/api/chats/{chat_id}/files", data={"file": (io.BytesIO(b"file content"), "plan.txt")},
                       content_type="multipart/form-data")
    assert upload.status_code == 201
    file_id = upload.get_json()["message"]["file_id"]
    stored = service._storage._root / "anna_ben_0" / file_id
    url = f"/api/chats/{chat_id}/files/{file_id}"

    own = anna.get(url)  # the sender downloads: the file stays
    assert own.status_code == 200 and own.data == b"file content"
    own.close()
    assert stored.is_file()
    assert "plan.txt" in own.headers["Content-Disposition"]

    listed = ben.get(f"/api/chats/{chat_id}/messages").get_json()["messages"][0]
    assert (listed["file_name"], listed["available"]) == ("plan.txt", True)

    other = ben.get(url)  # the other user downloads: the file is deleted afterwards
    assert other.status_code == 200 and other.data == b"file content"
    other.close()
    assert not stored.exists()
    assert ben.get(url).status_code == 404
    listed = ben.get(f"/api/chats/{chat_id}/messages").get_json()["messages"][0]
    assert listed["available"] is False


def test_upload_without_file_and_download_of_unknown_names_fail_cleanly():
    anna = client_of("anna")
    chat_id = create_chat(anna, "ben").get_json()["id"]
    assert anna.post(f"/api/chats/{chat_id}/files", data={}, content_type="multipart/form-data").status_code == 400
    for name in ("chat.txt", "..", "0" * 32):
        assert anna.get(f"/api/chats/{chat_id}/files/{name}").status_code == 404


@pytest.fixture
def small_limits():
    """Lets the routes work with tiny size limits for the length of one test."""
    storage = service._storage
    original = storage._limits
    storage._limits = ChatLimits(warn_bytes=800, max_bytes=1000, cleanup_target_bytes=500)
    yield
    storage._limits = original


def test_full_chat_with_lock_policy_rejects_new_content(small_limits):
    anna = client_of("anna")
    chat_id = create_chat(anna, "ben", full_policy="lock").get_json()["id"]
    statuses = [anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "x" * 100}).status_code for _ in range(15)]
    assert statuses[0] == 201 and statuses[-1] == 413
    chat = anna.get(f"/api/chats/{chat_id}/messages").get_json()["chat"]
    assert chat["warn"] is True and chat["used_bytes"] <= 1000
    assert anna.get(f"/api/chats/{chat_id}/messages").status_code == 200  # still readable


def test_full_chat_with_cleanup_policy_keeps_accepting_messages(small_limits):
    anna = client_of("anna")
    chat_id = create_chat(anna, "ben", full_policy="cleanup").get_json()["id"]
    for i in range(30):
        assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": f"{i:03d}" + "x" * 97}).status_code == 201
    texts = [m["text"][:3] for m in anna.get(f"/api/chats/{chat_id}/messages").get_json()["messages"]]
    assert texts[-1] == "029" and texts[0] != "000"


def test_icon_links_come_from_the_settings(monkeypatch):
    from python import config
    monkeypatch.setattr(config, "FILEBROWSER_URL", "https://files.example")
    monkeypatch.setattr(config, "JELLYFIN_URL", "")
    assert client_of("anna").get("/api/links").get_json() == {"filebrowser": "https://files.example", "jellyfin": ""}


def test_makemkv_link_is_only_sent_to_allowed_users(monkeypatch):
    from python import config
    monkeypatch.setattr(config, "MAKEMKV_URL", "http://rip.example")
    monkeypatch.setattr(config, "MAKEMKV_USERS", {"anna"})
    assert client_of("anna").get("/api/links").get_json()["makemkv"] == "http://rip.example"
    assert "makemkv" not in client_of("ben").get("/api/links").get_json()


# ---------- deleting a chat ----------

def test_both_users_can_delete_a_chat_with_everything_in_it():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = create_chat(anna, "ben").get_json()["id"]
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "hello"})
    anna.post(f"/api/chats/{chat_id}/files", data={"file": (io.BytesIO(b"data"), "a.txt")}, content_type="multipart/form-data")
    root = service._storage._root
    assert (root / "anna_ben_0").is_dir()

    assert ben.delete(f"/api/chats/{chat_id}").status_code == 200  # the other user deletes it
    assert not (root / "anna_ben_0").exists()
    assert [entry.name for entry in root.iterdir() if entry.name.startswith(".deleted")] == []  # trash is emptied
    for client in (anna, ben):
        assert client.get("/api/chats").get_json()["chats"] == []
        assert client.get(f"/api/chats/{chat_id}/messages").status_code == 404
    assert anna.delete(f"/api/chats/{chat_id}").status_code == 404


def test_a_stranger_cannot_delete_a_chat():
    chat_id = create_chat(client_of("anna"), "ben").get_json()["id"]
    assert client_of("carla").delete(f"/api/chats/{chat_id}").status_code == 404
    assert (service._storage._root / "anna_ben_0").is_dir()


def test_a_destroyed_chat_can_be_deleted_and_its_counters_go_with_it():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = password_chat(anna, "ben")
    for _ in range(4):
        ben.post(f"/api/chats/{chat_id}/unlock", json={"verifier": OTHER_VERIFIER})
    assert ben.delete(f"/api/chats/{chat_id}").status_code == 200
    with psycopg.connect(util.get_url()) as connection:
        assert connection.execute("SELECT count(*) FROM chat_failed_attempts").fetchone()[0] == 0


def test_chat_numbers_continue_after_a_delete_and_start_again_when_the_pair_has_no_chat_left():
    anna = client_of("anna")
    first = create_chat(anna, "ben").get_json()["id"]
    create_chat(anna, "ben")  # number 1
    anna.delete(f"/api/chats/{first}")
    assert create_chat(anna, "ben").get_json()["number"] == 2
    for chat in anna.get("/api/chats").get_json()["chats"]:
        anna.delete(f"/api/chats/{chat['id']}")
    again = create_chat(anna, "ben")
    assert again.status_code == 201 and again.get_json()["number"] == 0
    assert (service._storage._root / "anna_ben_0" / "chat.txt").is_file()


# ---------- changing the password ----------

NEW_SALT = base64.b64encode(bytes(range(100, 116))).decode()
NEW_VERIFIER = base64.b64encode(bytes(range(50, 82))).decode()


def read_times(client, chat_id) -> list[str]:
    return [m["time"] for m in client.get(f"/api/chats/{chat_id}/messages").get_json()["messages"] if m["kind"] == "m"]


def password_change(client, chat_id, payload_by_time, **overrides):
    body = {"current_verifier": VERIFIER, "salt": NEW_SALT, "verifier": NEW_VERIFIER,
            "messages": [{"time": t, "payload": p} for t, p in payload_by_time.items()], **overrides}
    return client.post(f"/api/chats/{chat_id}/password", json=body)


def test_changing_the_password_replaces_texts_keeps_the_rest_and_switches_the_verifier():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = password_chat(anna, "ben")
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT})
    anna.post(f"/api/chats/{chat_id}/files", data={"file": (io.BytesIO(b"data"), "a.txt")}, content_type="multipart/form-data")
    ben.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT})
    before = anna.get(f"/api/chats/{chat_id}/messages").get_json()["messages"]
    new_cipher = base64.b64encode(b"new cipher").decode()

    answer = password_change(ben, chat_id, {t: new_cipher for t in read_times(ben, chat_id)})  # the other user may do it
    assert answer.status_code == 200 and answer.get_json()["salt"] == NEW_SALT

    after = anna.get(f"/api/chats/{chat_id}/messages").get_json()["messages"]
    assert [(m["time"], m["sender"], m["kind"]) for m in after] == [(m["time"], m["sender"], m["kind"]) for m in before]
    assert [m["text"] for m in after if m["kind"] == "m"] == [new_cipher, new_cipher]
    assert [m["file_name"] for m in after if m["kind"] == "f"] == ["a.txt"]  # file line untouched
    url = f"/api/chats/{chat_id}/unlock"
    assert anna.post(url, json={"verifier": VERIFIER}).status_code == 401  # old password is dead
    assert anna.post(url, json={"verifier": NEW_VERIFIER}).status_code == 200
    # old key is refused when sending, new salt is accepted
    assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT}).status_code == 409
    assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": NEW_SALT}).status_code == 201


def test_a_wrong_current_password_is_counted_and_the_fourth_one_destroys_the_chat():
    anna = client_of("anna")
    chat_id = password_chat(anna, "ben")
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT})
    wrong = lambda: password_change(anna, chat_id, {t: CIPHER for t in read_times(anna, chat_id)}, current_verifier=OTHER_VERIFIER)
    answers = [wrong() for _ in range(3)]
    assert [a.status_code for a in answers] == [401, 401, 401]
    assert answers[2].get_json()["last_chance"] is True
    assert wrong().status_code == 410
    assert anna.get("/api/chats").get_json()["chats"][0]["destroyed"] is True


def test_a_chat_without_password_can_get_one_and_its_texts_become_cipher_text():
    anna, ben = client_of("anna"), client_of("ben")
    chat_id = create_chat(anna, "ben").get_json()["id"]
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "plain one"})
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "plain two"})
    body = {"salt": NEW_SALT, "verifier": NEW_VERIFIER,
            "messages": [{"time": t, "payload": CIPHER} for t in read_times(anna, chat_id)]}  # no current_verifier needed
    answer = ben.post(f"/api/chats/{chat_id}/password", json=body)
    assert answer.status_code == 200 and answer.get_json()["encrypted"] is True
    text = (service._storage._root / "anna_ben_0" / "chat.txt").read_text()
    assert "plain" not in text and text.count(CIPHER) == 2
    assert ben.post(f"/api/chats/{chat_id}/unlock", json={"verifier": NEW_VERIFIER}).status_code == 200


def test_a_change_with_missing_or_additional_messages_is_refused_and_changes_nothing():
    anna = client_of("anna")
    chat_id = password_chat(anna, "ben")
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT})
    times = read_times(anna, chat_id)
    folder_text = lambda: (service._storage._root / "anna_ben_0" / "chat.txt").read_text()
    original = folder_text()

    assert password_change(anna, chat_id, {}).status_code == 409  # a message is missing
    assert password_change(anna, chat_id, {times[0]: CIPHER, "2099-01-01T00:00:00.000000Z": CIPHER}).status_code == 409
    assert folder_text() == original
    assert anna.post(f"/api/chats/{chat_id}/unlock", json={"verifier": VERIFIER}).status_code == 200  # old password still valid
    assert not list((service._storage._root / "anna_ben_0").glob("*.new"))  # no draft is left behind


def test_invalid_password_changes_are_refused():
    anna = client_of("anna")
    chat_id = password_chat(anna, "ben")
    anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER, "salt": SALT})
    ok = {t: CIPHER for t in read_times(anna, chat_id)}
    assert password_change(anna, chat_id, ok, salt="nope").status_code == 400
    assert password_change(anna, chat_id, ok, verifier="short").status_code == 400
    assert password_change(anna, chat_id, {t: "plain text" for t in ok}).status_code == 400  # must be cipher text
    assert password_change(anna, chat_id, ok, messages="x").status_code == 400
    assert anna.post(f"/api/chats/{chat_id}/password", json={"current_verifier": VERIFIER}).status_code == 400
    assert client_of("carla").post(f"/api/chats/{chat_id}/password", json={}).status_code == 404


def test_a_change_that_makes_the_chat_larger_than_allowed_is_refused(small_limits):
    anna = client_of("anna")
    chat_id = create_chat(anna, "ben", full_policy="lock").get_json()["id"]
    for _ in range(8):
        anna.post(f"/api/chats/{chat_id}/messages", json={"payload": "x" * 100})
    huge = base64.b64encode(b"c" * 400).decode()
    answer = anna.post(f"/api/chats/{chat_id}/password", json={
        "salt": NEW_SALT, "verifier": NEW_VERIFIER,
        "messages": [{"time": t, "payload": huge} for t in read_times(anna, chat_id)]})
    assert answer.status_code == 413
    assert anna.get(f"/api/chats/{chat_id}/messages").get_json()["chat"]["encrypted"] is False


def test_messages_need_the_salt_of_the_chat():
    anna = client_of("anna")
    chat_id = password_chat(anna, "ben")
    assert anna.post(f"/api/chats/{chat_id}/messages", json={"payload": CIPHER}).status_code == 409
    plain = create_chat(anna, "carla").get_json()["id"]
    assert anna.post(f"/api/chats/{plain}/messages", json={"payload": "hi"}).status_code == 201
    assert anna.post(f"/api/chats/{plain}/messages", json={"payload": "hi", "salt": SALT}).status_code == 409
