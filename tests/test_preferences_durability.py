"""Saved settings, and the one way small files are saved."""

import json
import threading
import pytest

import preferences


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
    assert "blinds_enabled" in preferences.shown(DEFAULTS, "blinds", True)
    assert "blinds_enabled" not in preferences.shown(DEFAULTS, "blinds", False)
    assert "light_at" in preferences.shown(dict(DEFAULTS, theme="auto"), "screen", True)
    assert "light_at" not in preferences.shown(dict(DEFAULTS, theme="dark"), "screen", True)


def test_the_newest_value_ends_up_on_the_card_and_is_synced_last(tmp_path, monkeypatch):
    path, order = tmp_path / "appearance.json", []
    entered, release = threading.Event(), threading.Event()

    def sync(directory):
        order.append(json.loads(path.read_text())["theme"])  # already renamed into place
        entered.set()
        assert release.wait(3)

    monkeypatch.setattr(preferences, "sync_directory", sync)
    writer = preferences.Saver(str(path))
    writer.save({"theme": "light"})
    assert entered.wait(3) and not writer.settled.is_set()
    for theme in ("auto", "dark"):
        writer.save({"theme": theme})
    release.set()
    assert writer.settled.wait(3) and not writer.error
    assert order == ["light", "dark"]


@pytest.mark.parametrize("failing, error", [("os.replace", OSError()), ("sync_directory", OSError("full")), ("json.dump", TypeError("odd"))])
def test_a_failed_save_stays_visible_until_one_works(tmp_path, monkeypatch, failing, error):
    path = tmp_path / "appearance.json"
    path.write_text('{"theme": "light"}')

    def fail(*arguments, **options):
        raise error

    writer = preferences.Saver(str(path))
    with monkeypatch.context() as broken:
        broken.setattr("preferences." + failing, fail)
        writer.save({"theme": "dark"})
        assert writer.settled.wait(3) and writer.error
    assert json.loads(path.read_text())["theme"] in ("light", "dark")  # the old or the new file, never half of one
    assert not list(tmp_path.glob(".saving-*"))
    writer.save({"theme": "auto"})
    assert writer.settled.wait(3) and writer.error is None
    assert json.loads(path.read_text()) == {"theme": "auto"}
