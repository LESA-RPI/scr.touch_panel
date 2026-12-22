"""Real Tk press/release paths never contact room equipment."""

import subprocess
import pytest

from panel_guides import DEMO
from helpers import button, shared_worker, words

find_button = button


def touch(view, button):
    button.event_generate("<Enter>", x=10, y=10)
    button.event_generate("<ButtonPress-1>", x=10, y=10)
    view.root.update()
    assert view.press_active
    button.event_generate("<ButtonRelease-1>", x=10, y=10)
    view.root.update()
    assert not view.press_active


@pytest.mark.parametrize("destination", [
    "topic", "next", "previous", "back", "settings-page", "rail-home",
    "rail-settings", "rail-guide", "dock-home",
])
def test_rebuilt_buttons_finish_the_real_touch_release(view, destination):
    if destination == "settings-page":
        view.open_page("clock")
        text = "Appearance"
    elif destination == "topic":
        view.choose_guide(-1)
        text = DEMO[0]["title"] + "  ›"
    elif destination == "dock-home":
        view.show("legacy")
        text = "Home"
    else:
        view.choose_guide(1 if destination == "previous" else 0)
        text = {"next": "Next", "previous": "Previous", "back": "All help topics",
                "rail-home": "Home", "rail-settings": "Settings",
                "rail-guide": "Help"}[destination]
    view.root.update()
    touch(view, button(view, text))
    assert view.body.winfo_ismapped()


def test_screensaver_remains_wakeable_when_a_handoff_blocks_home(view):
    view.show("saver")
    view.root.update()
    view.release_target = "legacy"
    touch(view, button(view, "Touch anywhere for the lights"))
    assert view.page == "saver"
    view.release_target = None
    touch(view, button(view, "Touch anywhere for the lights"))
    assert view.page == "home"


@pytest.mark.parametrize("outcome", ["ready", "failed"])
def test_delayed_connection_check_stays_visible_and_navigation_responds(view, outcome):
    shared_worker(view)
    view.open_page("system")
    view.root.update()
    requests = []

    def delayed(action):
        requests.append(action)
        view.pending = {"action": action, "request_id": "test-check"}
        return True

    view.request = delayed
    button = find_button(view, "Check connection")
    position = (button.winfo_rootx(), button.winfo_rooty(), button.winfo_height())
    touch(view, button)
    assert requests == ["check"]
    assert button.winfo_ismapped() and button.cget("state") == "disabled"
    assert "Checking" in button.cget("text")
    assert position == (button.winfo_rootx(), button.winfo_rooty(), button.winfo_height())
    assert any(text.startswith("Reading") for text in words(view))
    assert view.connection_badge.cget("text") == "Checking"
    touch(view, view.home_button)
    assert view.page == "home" and view.body.winfo_ismapped()
    if outcome == "failed":
        view.fail_worker("The helper disconnected during the read")
    else:
        view.pending = None
        view.lighting_feedback("Current light settings checked. No lighting command was sent.")
        view.update_recovery_view()
    view.root.update()
    touch(view, view.guide_button)
    assert view.page in ("help", "tour") and requests == ["check"]
    view.worker = None


def test_real_check_then_sun_request_keeps_navigation_responsive(view):
    shared_worker(view)
    view.open_page("system")
    view.root.update()
    requests = []

    def delayed(action, arguments=None):
        requests.append((action, arguments))
        view.pending = {"action": action, "arguments": arguments or {}, "request_id": "test"}
        return True

    view.request = delayed
    touch(view, find_button(view, "Check connection"))
    assert requests == [("check", None)]
    view.pending = None  # The delayed fake helper has completed its read.
    view.lighting_feedback("Current light settings checked. No lighting command was sent.")
    view.update_light_buttons()
    touch(view, button(view, "Lights"))
    touch(view, button(view, "Programmes"))
    touch(view, button(view, "Start Sun"))
    assert requests == [("check", None), ("programme", {"name": "Sun"})]
    assert view.pending["action"] == "programme"
    touch(view, view.home_button)
    touch(view, view.guide_button)
    assert view.page in ("help", "tour") and len(requests) == 2
    view.worker = None


def test_pending_check_clears_uncertain_handoff_only_after_bounded_success(view):
    shared_worker(view)
    view.worker = None
    view.recovery.mark_uncertain("Legacy handoff did not confirm a preserved release.")
    view.light_state = "failed"
    view.open_page("system")
    view.root.update()
    requests = []

    def delayed(action):
        requests.append(action)
        view.pending = {"action": action, "request_id": "test-check"}
        return True

    def start(**kwargs):
        assert kwargs == {"legacy_return": True}
        view.legacy_returning = True
        view.recovery.begin_write("test-check", returning=True)
        delayed("return_legacy")

    view.start_worker = start
    touch(view, find_button(view, "Check connection"))
    assert view.recovery_snapshot()["status"] == "returning"
    assert view.recovery_snapshot()["write_blocked"]
    assert view.recovery.state["status"] == "uncertain" and view.ownership_blocked()
    view.pending = None
    view.recovery_result({"action": "return_legacy", "request_id": "test-check"},
                         {"state": "ready", "fixtures": 10})
    view.light_state = "ready"
    view.update_light_buttons()
    view.root.update()
    assert view.connection_badge.cget("text") == "Ready"
    assert view.recovery.state["status"] == "normal" and not view.ownership_blocked()
    assert requests == ["return_legacy"]
    view.worker = None


def test_real_check_reports_helper_start_failure_without_sticking_checking(view, monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("Isolated helper launch failure")

    view.args.live_lights = True
    view.args.journal, view.args.expected_master = "unused-test-receipt", "unused-test-master"
    view.light_state = "disconnected"
    view.open_page("system")
    view.root.update()
    monkeypatch.setattr(subprocess, "Popen", unavailable)
    touch(view, find_button(view, "Check connection"))
    assert view.worker is None and view.light_state == "failed"
    assert "cannot be controlled" in view.light_message.lower()
    assert find_button(view, "Check connection").winfo_ismapped()
    touch(view, view.home_button)
    assert view.page == "home" and view.body.winfo_ismapped()


def test_real_check_shows_checking_during_slow_helper_startup(view):
    worker = shared_worker(view)
    view.worker, view.worker_ready, view.light_state = None, False, "disconnected"

    def slow_launcher():
        view.worker = worker
        view.light_state = "connecting"

    view.start_worker = slow_launcher
    view.open_page("system")
    view.root.update()
    button = find_button(view, "Check connection")
    touch(view, button)
    assert view.pending is None and not view.worker_ready
    assert button.winfo_ismapped() and button.cget("state") == "disabled"
    assert button.cget("text") == "Checking…"
    assert any(text.startswith("Reading") for text in words(view))
    assert view.connection_badge.cget("text") == "Checking"
    touch(view, view.home_button)
    assert view.page == "home" and view.body.winfo_ismapped()
    assert not worker.stdin.getvalue()
    view.worker = None
