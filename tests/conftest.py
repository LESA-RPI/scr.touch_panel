"""Fixtures every test file can use; app/ and browser/ are importable everywhere."""

import subprocess
from io import StringIO
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "browser"), str(ROOT)]


@pytest.fixture
def view(monkeypatch):
    """The real panel in an invisible window; every external process and device call is blocked."""
    from helpers import panel

    original = panel.tk.Tk

    def invisible_root():
        try:
            root = original()
        except panel.tk.TclError:
            pytest.skip("Tk display unavailable; run with a display or xvfb-run")
        root.withdraw()
        root.maxsize(1280, 800)  # the panel's size, also on a smaller screen
        root.attributes("-alpha", 0)
        root.tk.call("tk", "scaling", 96 / 72)
        return root

    def blocked(*args, **kwargs):
        raise AssertionError("Navigation must never launch a device or subprocess")

    defaults, _ = panel.load_preferences(None)
    monkeypatch.setattr(panel, "load_preferences",
                        lambda path: (dict(defaults, theme="light", clock_format="24", idle_timeout=300), None))
    monkeypatch.setattr(panel.tk, "Tk", invisible_root)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    monkeypatch.setattr(panel.Panel, "start_weather", lambda self: None)
    monkeypatch.setattr(panel.Panel, "refresh_resources", lambda self: None)
    monkeypatch.setattr(panel.Panel, "poll_worker", lambda self: None)
    monkeypatch.setattr(sys, "stdout", StringIO())
    instance = panel.Panel(panel.arguments(["--windowed", "--logo", ""]))
    # Legacy's strip is a separate window, also kept invisible during these checks.
    instance.dock.attributes("-alpha", 0)
    instance.root.update()
    errors = []
    instance.root.report_callback_exception = lambda kind, value, tb: errors.append(value)
    yield instance
    instance.journal.close()
    instance.root.destroy()
    assert instance.journal.done.wait(2)
    assert not errors


@pytest.fixture
def remote_owner():
    """A panel with confirmed lights, as the website sees it; every action stays inside the test."""
    from helpers import Value, bare_panel

    owner = bare_panel(
        run_id="owner", sequence=1, view_generation=1, theme="light", light_state="ready",
        confirmed_power="on", confirmed_scene="Fid", confirmed_light="Fid",
        light_message="Light settings confirmed.",
        channel_values=[Value(25) for _ in range(8)], calls=[],
        emit=lambda *args, **kwargs: None, activity=lambda *args: None,
    )
    owner.args.live_lights = True
    owner.lights_on = lambda: owner.calls.append(owner.page)
    return owner


@pytest.fixture
def card(monkeypatch):
    from helpers import Card

    return Card(monkeypatch)
