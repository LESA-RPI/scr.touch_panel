"""Preference completion includes the filename and the newest queued selection."""

import json
import threading
import pytest

import preferences
from helpers import finish


DEFAULTS = {key: item.default for key, item in preferences.SETTINGS.items()}


@pytest.mark.parametrize("text", [
    None, "{", "[]", "x" * 5000, "[" * 4000, '{"theme": "broken"}', '{"blinds_enabled": 1}',
    '{"idle_timeout": true}', '{"idle_timeout": 61}', '{"light_at": 425}', '{"temperature_unit": "kelvin"}',
])
def test_a_missing_or_broken_file_starts_with_the_defaults(tmp_path, text):
    path = tmp_path / "appearance.json"
    if text is not None:
        path.write_text(text)
    settings, warning = preferences.load(str(path))
    assert settings == DEFAULTS and (warning is None) == (text is None)


def test_saved_settings_come_back_and_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "appearance.json"
    path.write_text('{"theme": "dark", "blinds_enabled": false, "lights": "on"}')
    assert preferences.load(str(path)) == (dict(DEFAULTS, theme="dark", blinds_enabled=False), None)


def test_every_setting_is_valid_as_shipped_and_shown_where_it_belongs():
    assert all(preferences.valid(key, value) for key, value in DEFAULTS.items())
    assert DEFAULTS["blinds_enabled"] is True  # blind movement is allowed unless someone locks it
    assert "blinds_enabled" in preferences.shown(DEFAULTS, "screen", True)
    assert "blinds_enabled" not in preferences.shown(DEFAULTS, "screen", False)
    assert "light_at" in preferences.shown(dict(DEFAULTS, theme="auto"), "appearance", True)
    assert "light_at" not in preferences.shown(dict(DEFAULTS, theme="dark"), "appearance", True)


def test_settled_waits_for_directory_sync_and_newest_pending_snapshot(
    tmp_path, monkeypatch
):
    entered = [threading.Event(), threading.Event()]
    release = [threading.Event(), threading.Event()]
    count = []

    def sync(directory):
        index = len(count)
        count.append(directory)
        entered[index].set()
        assert release[index].wait(3)

    monkeypatch.setattr(preferences, "sync_directory", sync)
    path = tmp_path / "appearance.json"
    writer = preferences.Preferences(str(path))
    try:
        assert writer.settled.is_set()
        writer.save({"theme": "light"})
        assert entered[0].wait(3)
        assert path.exists() and writer.writing and writer.pending is None
        assert not writer.settled.is_set()
        writer.save({"theme": "dark"})
        assert not writer.settled.is_set()
        release[0].set()
        assert entered[1].wait(3)
        assert writer.writing and not writer.settled.is_set()
        release[1].set()
        assert writer.settled.wait(3)
        assert not writer.writing and writer.pending is None and writer.error is None
        assert json.loads(path.read_text()) == {"theme": "dark"}
    finally:
        for event in release:
            event.set()
        finish(writer)


def test_atomic_replace_precedes_directory_sync_and_failure_remains_visible(
    tmp_path, monkeypatch
):
    order = []
    replace = preferences.os.replace

    def renamed(source, target):
        replace(source, target)
        order.append("replace")

    def failed_sync(directory):
        order.append("directory_sync")
        raise OSError("directory persistence unavailable")

    monkeypatch.setattr(preferences.os, "replace", renamed)
    monkeypatch.setattr(preferences, "sync_directory", failed_sync)
    writer = preferences.Preferences(str(tmp_path / "appearance.json"))
    try:
        writer.save({"theme": "light"})
        assert writer.settled.wait(3)
        assert order == ["replace", "directory_sync"]
        assert writer.error == "directory persistence unavailable"
        assert not writer.writing and writer.pending is None
    finally:
        finish(writer)


def test_later_success_clears_persistence_failure(tmp_path, monkeypatch):
    attempts = []

    def sync(directory):
        attempts.append(directory)
        if len(attempts) == 1:
            raise OSError("temporary storage error")

    monkeypatch.setattr(preferences, "sync_directory", sync)
    path = tmp_path / "appearance.json"
    writer = preferences.Preferences(str(path))
    try:
        writer.save({"theme": "light"})
        assert writer.settled.wait(3) and writer.error
        writer.save({"theme": "dark"})
        assert writer.settled.wait(3) and writer.error is None
        assert json.loads(path.read_text()) == {"theme": "dark"}
    finally:
        finish(writer)
