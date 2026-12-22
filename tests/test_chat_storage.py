"""Tests of the chat folders: line format, size limits, clean up and path safety."""
import io

import pytest

from python.chat_storage import (
    POLICY_CLEANUP,
    ChatChangedError,
    POLICY_LOCK,
    ChatFullError,
    ChatLine,
    ChatStorage,
    FileNotInChatError,
    UnsafePathError,
    escape_field,
    parse_line,
    unescape_field,
)
from python.config import ChatLimits

# Tiny limits so that the tests do not have to write 100 MB
LIMITS = ChatLimits(warn_bytes=800, max_bytes=1000, cleanup_target_bytes=500)
FOLDER = "anna_ben_0"


@pytest.fixture
def storage(work_dir) -> ChatStorage:
    chat_storage = ChatStorage(work_dir, LIMITS)
    chat_storage.create_chat_folder(FOLDER)
    return chat_storage


def test_escape_round_trip_keeps_tabs_line_breaks_and_backslashes():
    text = "a\tb\nc\r\\d \\n literal, umlauts äöü, emoji 🙂"
    assert "\t" not in escape_field(text) and "\n" not in escape_field(text)
    assert unescape_field(escape_field(text)) == text


def test_line_round_trip_and_damaged_lines():
    line = ChatLine("2026-01-01T00:00:00.000001Z", "anna", "m", "hello\nworld")
    assert parse_line(line.to_text()) == line
    assert parse_line("only\ttwo") is None
    assert parse_line("t\ts\tx\tpayload") is None  # unknown kind
    assert parse_line("t\ts\tf\tno-separator") is None  # file line without original name


def test_messages_are_stored_and_can_be_read_after_a_time(storage):
    first = storage.add_message(FOLDER, "anna", "one", POLICY_LOCK)
    second = storage.add_message(FOLDER, "ben", "two\nlines", POLICY_LOCK)
    assert [line.payload for line in storage.read_lines(FOLDER)] == ["one", "two\nlines"]
    assert [line.payload for line in storage.read_lines(FOLDER, after=first.time)] == ["two\nlines"]
    assert storage.read_lines(FOLDER, after=second.time) == []


def test_times_always_increase_even_for_messages_in_the_same_moment(storage):
    times = [storage.add_message(FOLDER, "anna", str(i), POLICY_LOCK).time for i in range(20)]
    assert times == sorted(set(times))


@pytest.mark.parametrize("name", ["", ".", "..", "../x", "a/b", "a\\b", "a\0b"])
def test_folder_names_cannot_leave_the_messenger_directory(storage, name):
    with pytest.raises(UnsafePathError):
        storage.chat_dir(name)


def test_lock_policy_rejects_content_that_does_not_fit_and_keeps_everything(storage):
    while True:
        try:
            storage.add_message(FOLDER, "anna", "x" * 40, POLICY_LOCK)
        except ChatFullError:
            break
    before = storage.read_lines(FOLDER)
    assert storage.used_bytes(FOLDER) <= LIMITS.max_bytes
    with pytest.raises(ChatFullError):
        storage.add_message(FOLDER, "anna", "x" * 40, POLICY_LOCK)
    assert storage.read_lines(FOLDER) == before


def test_cleanup_policy_deletes_the_oldest_content_down_to_the_target(storage):
    for i in range(40):
        storage.add_message(FOLDER, "anna", f"{i:03d}" + "x" * 37, POLICY_CLEANUP)
    payloads = [line.payload[:3] for line in storage.read_lines(FOLDER)]
    assert storage.used_bytes(FOLDER) <= LIMITS.max_bytes
    assert payloads[-1] == "039"  # the newest message is kept
    assert payloads == sorted(payloads) and payloads[0] != "000"  # the oldest are gone, order is kept
    # a clean up happened at least once, so the chat went below the target before growing again
    assert len(payloads) < 40


def test_cleanup_goes_below_the_target_size(storage):
    while storage.used_bytes(FOLDER) + 60 <= LIMITS.max_bytes:
        storage.add_message(FOLDER, "anna", "x" * 40, POLICY_CLEANUP)
    storage.add_message(FOLDER, "anna", "y" * 40, POLICY_CLEANUP)  # first message that triggers the clean up
    assert storage.used_bytes(FOLDER) <= LIMITS.cleanup_target_bytes + 100


def test_shared_file_is_stored_counted_and_deleted(storage):
    line = storage.add_file(FOLDER, "anna", "report.pdf", io.BytesIO(b"x" * 200), POLICY_LOCK)
    assert line.kind == "f" and line.original_file_name == "report.pdf"
    assert storage.file_path(FOLDER, line.stored_file_name).read_bytes() == b"x" * 200
    assert storage.used_bytes(FOLDER) >= 200
    storage.delete_file(FOLDER, line.stored_file_name)
    assert not storage.file_exists(FOLDER, line.stored_file_name)
    with pytest.raises(FileNotInChatError):
        storage.file_path(FOLDER, line.stored_file_name)


def test_file_names_with_pipe_and_tab_survive(storage):
    line = storage.add_file(FOLDER, "anna", "a|b\tc.txt", io.BytesIO(b"1"), POLICY_LOCK)
    assert storage.read_lines(FOLDER)[0].original_file_name == "a|b\tc.txt"
    assert storage.find_file_line(FOLDER, line.stored_file_name) is not None


def test_cleanup_also_deletes_the_shared_files_of_deleted_lines(storage):
    old = storage.add_file(FOLDER, "anna", "old.bin", io.BytesIO(b"o" * 300), POLICY_CLEANUP)
    for i in range(12):
        storage.add_message(FOLDER, "ben", f"{i:03d}" + "x" * 37, POLICY_CLEANUP)
    assert not storage.file_exists(FOLDER, old.stored_file_name)
    assert storage.used_bytes(FOLDER) <= LIMITS.max_bytes


def test_file_that_cannot_fit_is_rejected_without_deleting_old_messages(storage):
    storage.add_message(FOLDER, "anna", "keep me", POLICY_CLEANUP)
    with pytest.raises(ChatFullError):
        storage.add_file(FOLDER, "ben", "huge.bin", io.BytesIO(b"h" * 1500), POLICY_CLEANUP)
    assert [line.payload for line in storage.read_lines(FOLDER)] == ["keep me"]
    assert list((storage.chat_dir(FOLDER).parent / ".uploads").iterdir()) == []  # no half written upload is left


def test_file_with_lock_policy_is_rejected_when_full(storage):
    storage.add_file(FOLDER, "anna", "a.bin", io.BytesIO(b"a" * 900), POLICY_LOCK)
    with pytest.raises(ChatFullError):
        storage.add_file(FOLDER, "ben", "b.bin", io.BytesIO(b"b" * 200), POLICY_LOCK)
    assert len(storage.read_lines(FOLDER)) == 1


@pytest.mark.parametrize("name", ["../chat.txt", "chat.txt", "ZZ" * 16, "abc"])
def test_only_generated_file_names_are_accepted(storage, name):
    assert not storage.file_exists(FOLDER, name)
    with pytest.raises(FileNotInChatError):
        storage.file_path(FOLDER, name)


def test_corrupting_a_chat_keeps_the_size_and_destroys_the_content(storage):
    for i in range(5):
        storage.add_message(FOLDER, "anna", f"message {i}", POLICY_LOCK)
    size = storage.used_bytes(FOLDER)
    storage.corrupt_chat_text(FOLDER)
    assert storage.used_bytes(FOLDER) == size
    assert storage.read_lines(FOLDER) == []


def test_rewriting_payloads_keeps_time_sender_and_file_lines(storage):
    first = storage.add_message(FOLDER, "anna", "one", POLICY_LOCK)
    file_line = storage.add_file(FOLDER, "ben", "f.bin", io.BytesIO(b"1234"), POLICY_LOCK)
    second = storage.add_message(FOLDER, "ben", "two", POLICY_LOCK)
    calls = []
    storage.rewrite_message_payloads(FOLDER, {first.time: "AAAA", second.time: "BBBB"},
                                     commit=lambda: calls.append("commit"), undo=lambda: calls.append("undo"))
    lines = storage.read_lines(FOLDER)
    assert [(l.time, l.sender, l.kind, l.payload) for l in lines] == [
        (first.time, "anna", "m", "AAAA"), (file_line.time, "ben", "f", file_line.payload), (second.time, "ben", "m", "BBBB")]
    assert calls == ["commit"]


def test_rewriting_refuses_a_different_set_of_messages(storage):
    line = storage.add_message(FOLDER, "anna", "one", POLICY_LOCK)
    for wrong in ({}, {line.time: "A", "x": "B"}, {"x": "A"}):
        with pytest.raises(ChatChangedError):
            storage.rewrite_message_payloads(FOLDER, wrong, commit=lambda: pytest.fail("must not commit"), undo=lambda: None)
    assert storage.read_lines(FOLDER)[0].payload == "one"


def test_rewriting_is_undone_when_the_commit_fails(storage):
    line = storage.add_message(FOLDER, "anna", "one", POLICY_LOCK)

    def failing_commit():
        raise RuntimeError("database down")

    with pytest.raises(RuntimeError):
        storage.rewrite_message_payloads(FOLDER, {line.time: "NEW"}, commit=failing_commit, undo=lambda: None)
    assert storage.read_lines(FOLDER)[0].payload == "one"
    assert not (storage.chat_dir(FOLDER) / "chat.txt.new").exists()


def test_rewriting_that_would_exceed_the_limit_is_refused(storage):
    line = storage.add_message(FOLDER, "anna", "one", POLICY_LOCK)
    with pytest.raises(ChatFullError):
        storage.rewrite_message_payloads(FOLDER, {line.time: "A" * 2000}, commit=lambda: None, undo=lambda: None)
    assert storage.read_lines(FOLDER)[0].payload == "one"


def test_a_chat_folder_can_be_trashed_restored_and_purged(storage):
    storage.add_message(FOLDER, "anna", "keep", POLICY_LOCK)
    trash = storage.trash_chat_folder(FOLDER)
    assert trash is not None and not storage.chat_dir(FOLDER).exists()
    storage.restore_chat_folder(trash, FOLDER)
    assert storage.read_lines(FOLDER)[0].payload == "keep"
    trash = storage.trash_chat_folder(FOLDER)
    storage.purge(trash)
    assert not trash.exists() and not storage.chat_dir(FOLDER).exists()
    assert storage.trash_chat_folder(FOLDER) is None  # nothing to trash any more
