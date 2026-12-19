"""The browser may submit only bounded commands to the existing UI owner."""

import queue
import threading
import time
from types import SimpleNamespace
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from lighting_recovery import LightingRecovery
from panel_control import command, Bridge
from panel_remote import execute
from panel_remote import snapshot
from design_tokens import THEMES
from room_controls import blind_readiness


def envelope(action="off", arguments=None, revision="current", id="test-command-00001"):
    return {
        "id": id,
        "revision": revision,
        "action": action,
        "arguments": arguments or {},
    }


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("connected", [False, True])
@pytest.mark.parametrize("busy", [False, True])
def test_blind_readiness_prioritizes_connection_without_changing_permission(enabled, connected, busy):
    state = blind_readiness(enabled, connected, busy)
    assert state["enabled"] is enabled and state["connected"] is connected
    assert state["available"] is (enabled and connected and not busy)
    assert state["reason"] == (
        "Not connected" if not connected else "Locked in settings" if not enabled
        else "Room controls busy" if busy else "Controls unlocked"
    )


def test_commands_reject_blinds_shell_paths_extra_fields_and_invalid_numbers():
    for value in [
        envelope("blinds"),
        envelope("shell", {"command": "echo hi"}),
        dict(envelope(), path="/tmp/x"),
        envelope("cct", {"cct": True, "intensity": 1000}),
        envelope("channels", {"values": [100] * 7}),
        envelope("channels", {"values": [101] * 8}),
        envelope("idle", {"value": True}),
        envelope("blinds_display", {"value": "enabled"}),
        envelope([], {}),
        envelope("cct", {"cct": 3500, "intensity": 1901}),
    ]:
        with pytest.raises(ValueError):
            command(value)
    assert command(envelope("cct", {"cct": 3500, "intensity": 1000}))["action"] == "cct"


def test_stale_expired_and_duplicate_commands_never_dispatch_twice():
    bridge = Bridge.__new__(Bridge)
    import collections

    bridge.requests = queue.Queue()
    bridge.receipts = collections.OrderedDict()
    bridge.fingerprints = {}
    bridge.lock = threading.Lock()
    calls = []

    def put(value, expired=False):
        item = {
            "value": value,
            "deadline": time.monotonic() + (-1 if expired else 2),
            "cancelled": False,
            "done": threading.Event(),
        }
        bridge.requests.put(item)
        bridge.drain(
            lambda: {"revision": "current"},
            lambda value: calls.append(value) or {"ok": True, "code": 202},
        )
        return item["reply"]

    stale = envelope(revision="old", id="stale-command-0001")
    expired = envelope(id="expired-command-0001")
    assert put(stale)["code"] == 409 and not calls
    assert put(expired, True)["code"] == 408 and not calls
    assert put(expired)["code"] == 408 and not calls
    assert bridge.receipts[stale["id"]]["id"] == stale["id"]
    assert bridge.receipts[expired["id"]]["id"] == expired["id"]
    first = put(envelope())
    assert first["ok"] and len(calls) == 1
    assert put(envelope()) == first and len(calls) == 1
    assert put(envelope("on"))["code"] == 409 and len(calls) == 1

    def broken(value):
        if value["id"] == "broken-command-0001":
            raise TypeError("Unexpected owner failure")
        return {"ok": True, "code": 202}

    for key in ("broken-command-0001", "later-command-0001"):
        bridge.requests.put({"value": envelope(id=key), "deadline": time.monotonic() + 2,
                             "cancelled": False, "done": threading.Event()})
    bridge.drain(lambda: {"revision": "current"}, broken)
    assert bridge.receipts["broken-command-0001"]["code"] == 503
    assert bridge.receipts["later-command-0001"]["ok"]
    assert put(envelope(id="broken-command-0001"))["code"] == 503
    assert len(calls) == 1


def test_remote_light_action_is_blocked_when_owner_busy_uncertain_legacy_or_studying(
    monkeypatch,
):
    import panel_remote

    owner = SimpleNamespace(lights_on=lambda: pytest.fail("Must not call the owner"))
    for state in (
        {"busy": True, "can_control": True},
        {"busy": False, "can_control": False},
    ):
        monkeypatch.setattr(panel_remote, "snapshot", lambda panel: state)
        with pytest.raises(RuntimeError):
            execute(owner, envelope("on"))
    sent = []
    monkeypatch.setattr(
        panel_remote, "snapshot", lambda panel: {"busy": False, "can_control": True}
    )
    owner = SimpleNamespace(
        idle_active=False,
        lights_on=lambda: sent.append("existing owner"),
        emit=lambda *a, **kw: None,
        activity=lambda *a: None,
        pending=None,
    )
    assert execute(owner, envelope("on"))["ok"] and sent == ["existing owner"]


def test_theme_text_contrast_and_neutral_dark_surfaces():
    def rgb(value):
        return [int(value[i : i + 2], 16) / 255 for i in (1, 3, 5)]

    def light(value):
        return sum(
            c * w
            for c, w in zip(
                [
                    c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                    for c in rgb(value)
                ],
                (0.2126, 0.7152, 0.0722),
            )
        )

    def ratio(a, b):
        high, low = sorted((light(a), light(b)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    for theme in THEMES.values():
        for fg, bg in [
            ("ink", "bg"),
            ("muted", "bg"),
            ("ink", "control"),
            ("muted", "control"),
            ("selected_ink", "accent"),
            ("selected_ink", "accent_pressed"),
            ("ink", "pressed"),
            ("good", "control"),
            ("warning", "control"),
            ("warning", "bg"),
        ]:
            assert ratio(theme[fg], theme[bg]) >= 4.5, (fg, bg, theme)
    assert all(
        len(set(rgb(THEMES["dark"][key]))) == 1
        for key in ("bg", "surface", "control", "border", "pressed")
    )


def test_blind_permission_is_strict_and_independent_of_visibility_and_connection():
    import preferences
    from scr_touch_panel import Panel

    assert preferences.validated({}) == {}  # old files retain the disabled default
    assert preferences.validated({"blinds_enabled": False}) == {"blinds_enabled": False}
    for invalid in (1, 0, "true", None):
        with pytest.raises(ValueError):
            preferences.validated({"blinds_enabled": invalid})
        with pytest.raises(ValueError):
            command(envelope("blinds_enabled", {"value": invalid}))
    state = Panel.__new__(Panel)
    state.recovery = LightingRecovery()
    state.pending = state.queued_intent = state.release_target = state.closing = None
    state.mode = "room"
    state.blinds_display = "hidden"
    state.blinds_enabled = False
    messages = []
    calls = []
    state.status_text = SimpleNamespace(set=messages.append)
    for name in ("lift", "open", "close"):
        assert command(envelope("blind", {"name": name}))
        assert not state.blind_command(name)
    assert state.blind_state()["detail"] == "Disabled"
    assert state.blind_state()["reason"] == "Not connected"
    state.blinds_enabled = True
    assert not state.blind_command("open")
    assert state.blind_state()["detail"] == "Disabled"
    assert state.blind_state()["reason"] == "Not connected"
    state.blinds_connected = state.worker_ready = True
    state.worker = SimpleNamespace(poll=lambda: None)
    state.request = lambda action, args: calls.append((action, args)) or True
    state.lighting_feedback = state.update_light_buttons = lambda *unused: None
    for field, value in [
        ("pending", {}),
        ("queued_intent", True),
        ("release_target", "original"),
        ("closing", True),
        ("mode", "original"),
    ]:
        previous = getattr(state, field)
        setattr(state, field, value or True)
        assert not state.blind_command("lift")
        setattr(state, field, previous)
    assert calls == []
    for name in ("lift", "open", "close"):
        assert state.blind_command(name)
    assert calls == [("blind", {"name": name}) for name in ("lift", "open", "close")]
    with pytest.raises(ValueError):
        state.blind_command("shell")
    state.blinds_enabled = False
    assert not state.blind_command("open") and len(calls) == 3


def test_remote_blind_action_uses_owner_readiness_and_never_bypasses_setting(
    monkeypatch,
):
    import panel_remote

    calls = []
    owner = SimpleNamespace(
        blind_command=lambda name: calls.append(name) or True,
        emit=lambda *a, **kw: None,
        activity=lambda *a: None,
        pending=None,
    )
    for available in (False, True):
        monkeypatch.setattr(
            panel_remote,
            "snapshot",
            lambda panel: {
                "busy": False,
                "blinds": {"available": available, "detail": "Disabled in settings"},
            },
        )
        if not available:
            with pytest.raises(RuntimeError):
                execute(owner, envelope("blind", {"name": "lift"}))
            assert not calls
        else:
            assert execute(owner, envelope("blind", {"name": "lift"}))["ok"]
    assert calls == ["lift"]


@pytest.fixture
def remote_owner():
    """Complete cached presentation state; every action stays inside this fake owner."""
    def variable(value):
        return SimpleNamespace(get=lambda: value)

    owner = SimpleNamespace(
        args=SimpleNamespace(live_lights=True, timezone="America/New_York", light_at=420, dark_at=1140),
        pending=None, queued_intent=None, release_target=None, closing=None,
        press_active=False, idle_active=False,
        light_state="ready", mode="room",
        run_id="owner", sequence=1, control_sequence=1, view_generation=1,
        confirmed_power="on", confirmed_scene="Fid", confirmed_light="Fid scene",
        confirmed_at=None, light_message="Light settings confirmed.",
        cct=variable(3500), intensity=variable(1000),
        channel_values=[variable(25) for _ in range(8)],
        theme_choice="light", theme="light", clock_24=False, temperature_unit="f",
        idle_timeout=300, help_on=True, blinds_display="disabled", blinds_enabled=False,
        weather_reading=None, weather_good=None,
        health_cache={}, room_status="Not checked",
        blind_state=lambda: {"available":False},
        emit=lambda *args, **kwargs: None, activity=lambda *args: None,
    )
    for name, value in THEMES["light"].items():
        setattr(owner, name, value)
    owner.calls = []
    owner.lights_on = lambda: owner.calls.append(owner.mode)
    return owner


@pytest.mark.parametrize("mode", ["room", "guide", "settings", "health", "about", "advanced", "visitor"])
def test_remote_lighting_uses_current_owner_without_changing_beta_page(remote_owner, mode):
    remote_owner.mode = mode
    assert snapshot(remote_owner)["can_control"] is True
    assert execute(remote_owner, envelope("on"))["ok"]
    assert remote_owner.calls == [mode]
    assert remote_owner.mode == mode


@pytest.mark.parametrize("field,value", [
    ("mode", "original"),  # a blank screen does not block the website
    ("pending", {"request_id":"pending"}), ("queued_intent", {"action":"on"}),
    ("release_target", "original"), ("closing", "exit"), ("press_active", True),
    ("light_state", "failed"), ("light_state", "connecting"),
    ("power_busy", lambda: True),
])
def test_remote_lighting_keeps_safety_locks_on_every_beta_page(remote_owner, field, value):
    remote_owner.mode = "guide"
    setattr(remote_owner, field, value)
    state = snapshot(remote_owner)
    assert state["can_control"] is False and state["lights"]["power"] is None
    assert state["lights"]["confirmed_power"] == "on"
    with pytest.raises(RuntimeError):
        execute(remote_owner, envelope("on"))
    assert not remote_owner.calls


def test_extended_lighting_commands_keep_bounded_public_shapes():
    assert command(envelope("gradient"))["action"] == "gradient"
    for name in ("Sun", "Circ", "Stop"):
        assert command(envelope("programme", {"name": name}))["arguments"] == {"name": name}
    for value in (
        envelope("gradient", {"target": "all"}),
        envelope("programme", {"name": "arbitrary script"}),
        envelope("programme", {"name": True}),
        envelope("programme", {"name": "Sun", "path": "/tmp/programme"}),
    ):
        with pytest.raises(ValueError):
            command(value)


def test_remote_gradient_and_programme_call_existing_owner_without_navigation(remote_owner):
    remote_owner.mode = "guide"
    remote_owner.light_capabilities = {"gradient": True, "programmes": True}
    remote_owner.apply = lambda action, **values: remote_owner.calls.append((action, values))
    remote_owner.programme_command = lambda name: remote_owner.calls.append(("programme", name)) or True
    assert execute(remote_owner, envelope("gradient"))["ok"]
    assert execute(remote_owner, envelope("programme", {"name": "Stop"}))["ok"]
    assert remote_owner.calls == [("gradient", {"immediate": True}), ("programme", "Stop")]
    assert remote_owner.mode == "guide"


def test_remote_legacy_opens_original(remote_owner):
    remote_owner.show = lambda mode: (remote_owner.calls.append(mode), setattr(remote_owner, "mode", mode))
    remote_owner.legacy_entry_blocker = lambda: None  # the real panel always has this check
    assert execute(remote_owner, envelope("legacy"))["ok"]
    assert remote_owner.calls == ["original"] and remote_owner.mode == "original"


def test_remote_power_permits_only_reboot(remote_owner):
    remote_owner.request_power = lambda operation, **kwargs: remote_owner.calls.append(operation)
    args = {"operation": "reboot", "confirmed": True}
    for unacknowledged in (args, dict(args, acknowledged=False), dict(args, acknowledged=1)):
        with pytest.raises(ValueError, match="stopped any recording or experiment"):
            execute(remote_owner, envelope("power", unacknowledged))
    with pytest.raises(ValueError, match="reboot only"):
        execute(remote_owner, envelope("power", dict(args, operation="shutdown", acknowledged=True)))
    assert not remote_owner.calls
    assert execute(remote_owner, envelope("power", dict(args, acknowledged=True)))["ok"]
    assert remote_owner.calls == ["reboot"]


@pytest.mark.parametrize("age, offset, failed", [(43, 0, False), (1801, 0, False), (43, 1, False), (43, 0, True)])
def test_weather_snapshot_uses_panel_freshness(remote_owner, monkeypatch, age, offset, failed):
    from datetime import date, timedelta
    from panel_screensaver import PanelScreensaver
    import panel_screensaver

    day = (date.today() - timedelta(days=offset)).isoformat()
    remote_owner.weather_reading = {name: day + time for name, time in
                                   (("model_time", "T12:00"), ("sunrise", "T06:00"), ("sunset", "T18:00"))}
    remote_owner.weather_good = 5000 - age
    remote_owner.weather_refresh_failed = failed
    remote_owner.weather_is_earlier = lambda: PanelScreensaver.weather_is_earlier(remote_owner)
    monkeypatch.setattr(panel_screensaver, "monotonic", lambda: 5000)
    assert snapshot(remote_owner)["weather"]["daily_current"] is (age < 1800 and offset == 0 and not failed)
    assert "daily_current" not in remote_owner.weather_reading


def test_blank_screen_leaves_website_lighting_available(remote_owner):
    remote_owner.mode = "black"
    assert snapshot(remote_owner)["can_control"] is True
    execute(remote_owner, envelope("on"))
    assert remote_owner.calls and remote_owner.mode == "black"  # the screen stays blank


def test_every_website_command_is_in_the_shared_table():
    """One-to-one: the website can only send what the panel's command table defines."""
    import re
    from panel_remote import COMMANDS
    js = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).resolve().parents[1] / "browser" / "js").glob("*.js"))
    sent = set(re.findall(r'data-cmd="([a-z_]+)"', js)) | set(re.findall(r"send\('([a-z_]+)'", js))
    sent |= set(re.findall(r"pref\('([a-z_]+)'", js))
    assert sent and sent <= set(COMMANDS), sent - set(COMMANDS)
    assert all(entry.run for name, entry in COMMANDS.items() if name != "refresh_status")
