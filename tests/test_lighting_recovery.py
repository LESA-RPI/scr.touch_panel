"""Everyday control returns only after confirmed ownership and fresh acquisition."""

import json

import pytest

import lighting_recovery
from helpers import on_card
from lighting_recovery import LightingRecovery


def test_the_newest_note_is_the_one_on_the_card(tmp_path, card):
    guard = LightingRecovery(tmp_path / "lighting.json")
    card.free.clear()
    guard.enter_legacy()
    guard.mark_uncertain("Legacy handoff did not confirm a preserved release.")
    assert guard.state["status"] == "uncertain" and guard.pending and not guard.error
    card.free.set()
    assert on_card(guard).state["status"] == "uncertain" and not guard.pending


def test_a_card_that_never_answers_counts_as_failed(tmp_path, card, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(lighting_recovery, "monotonic", lambda: now[0])
    guard = LightingRecovery(tmp_path / "lighting.json")
    card.free.clear()
    guard.begin_restart()
    now[0] += lighting_recovery.SAVE_WITHIN_S - 1
    guard.finish_restart_check()  # a second note does not start the waiting time again
    assert guard.pending and not guard.error
    now[0] += 2
    assert guard.error and not guard.pending
    card.free.set()
    assert guard.saver.settled.wait(5)
    assert not guard.error  # it did answer after all


def test_everyday_commands_stay_in_memory_and_never_wait_for_storage(tmp_path):
    path = tmp_path / "lighting.json"
    guard = LightingRecovery(path)
    guard.begin_write("one-command")
    assert not guard.pending and guard.public()["status"] == "writing"
    guard.finish_write("one-command")
    assert guard.state["status"] == "normal"
    assert not path.exists()


@pytest.mark.parametrize("status", ["uncertain", "legacy"])
def test_persisted_handoff_can_retry_bounded_return(tmp_path, status):
    path = tmp_path / "lighting.json"
    path.write_text(json.dumps(dict(LightingRecovery().state, status=status)))
    guard = LightingRecovery(path)
    assert not guard.error and guard.public()["can_check"] and guard.state["status"] == status
    guard.begin_write("check-connection", returning=True)
    restarted = on_card(guard)
    assert restarted.public()["can_check"] and restarted.state["status"] == "uncertain"
    restarted.begin_write("retry", returning=True)
    restarted.finish_write("retry")
    assert on_card(restarted).state["status"] == "normal"


def test_mismatched_response_never_resolves_pending_write(tmp_path):
    guard = LightingRecovery(tmp_path / "lighting.json")
    guard.begin_write("command-one")
    with pytest.raises(ValueError):
        guard.finish_write("command-two")
    assert guard.request_id == "command-one"
    guard.finish_write("command-one")
    with pytest.raises(ValueError):
        guard.finish_write("command-one")


@pytest.mark.parametrize("raw", ("{", "[]", "null", "x" * 8193))
def test_malformed_storage_fails_closed_and_is_preserved(tmp_path, raw):
    path = tmp_path / "lighting.json"
    path.write_text(raw)
    guard = LightingRecovery(path)
    assert guard.error and guard.state["status"] == "uncertain"
    assert path.read_text() == raw
    assert guard.public()["can_check"]  # a person can start again from a fresh check
    guard.retry()
    assert not on_card(guard).error and guard.public()["status"] == "uncertain"


@pytest.mark.parametrize("key,value", (("version", True), ("status", "unknown"),
                                      ("updated_at", float("nan")), ("updated_at", 10 ** 300),
                                      ("revision", -1)))
def test_semantically_invalid_state_also_fails_closed(tmp_path, key, value):
    path = tmp_path / "lighting.json"
    state = dict(LightingRecovery().state, **{key: value})
    path.write_text(json.dumps(state))
    guard = LightingRecovery(path)
    assert guard.error and guard.state["status"] == "uncertain"


def test_without_a_working_card_only_everyday_light_commands_start(tmp_path, card):
    path = tmp_path / "lighting.json"
    guard = LightingRecovery(path)
    card.broken = "storage unavailable"
    guard.retry()
    assert guard.saver.settled.wait(5) and guard.error
    for start in (guard.enter_legacy, guard.begin_restart, lambda: guard.begin_write("blinds", blind=True)):
        with pytest.raises(RuntimeError, match="memory card"):
            start()
    guard.begin_write("lights")
    guard.finish_write("lights")
    assert guard.state["status"] == "normal" and not path.exists()