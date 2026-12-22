"""Room diagnostics reuses the System tool and the existing read-only check."""

from panel_recovery import BLINDS_UNCONFIRMED
from types import SimpleNamespace

import pytest
from helpers import button, fake_room_actions, panel, shared_worker, widgets, words


import panel_recovery
from room_actions import RESTART_NOTES


def test_restart_lights_dialog_requires_confirmation_and_rechecks_the_slot(view):
    shared_worker(view)
    view.room_actions = fake_room_actions(configured=True, running=None, result=None, rows=list)
    view.recovery.path = None
    started = []
    view.room_actions.start = lambda verb: started.append(verb) or True
    view.open_page("system")

    def open_dialog():
        button(view, "Restart lights").invoke()
        dialog = view.root.grab_current()
        assert dialog.title() == "Restart lights?"
        assert view.recovery.restart_pending is False and started == []
        assert any(isinstance(widget, panel.tk.Label) and widget.cget("text") ==
                   RESTART_NOTES["restart-lights"]
                   for widget in widgets(dialog))
        return {widget.cget("text"): widget for widget in widgets(dialog) if isinstance(widget, panel.tk.Button)}

    open_dialog()["Cancel"].invoke()
    assert view.root.grab_current() is None
    confirm = open_dialog()["Restart lights"]
    view.room_actions.running = "status"
    confirm.invoke()
    assert started == [] and not view.recovery.restart_pending
    assert any("room computer is busy" in text for text in words(view))
    view.root.grab_current()._buttons[0].invoke()
    view.room_actions.running = None
    view.refresh_page()
    open_dialog()["Restart lights"].invoke()
    assert started == ["restart-lights"] and view.recovery.restart_pending


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_restart_and_legacy_controls_show_current_blocker_at_panel_size(view, theme):
    shared_worker(view)
    view.choose("theme", theme)
    view.room_actions = fake_room_actions(configured=True, running="status", progress="",
                                        result=None, rows=list)
    view.open_page("system")
    view.root.update()
    assert (view.root.winfo_width(), view.root.winfo_height()) == (1280, 800)
    assert button(view, "Restart lights").cget("state") == "disabled"
    assert any("room computer is busy" in text for text in words(view))
    assert button(view, "Legacy").cget("state") == "normal"

    view.room_actions.running = "restart-lights"
    view.update_light_buttons()
    assert view.connection_badge.cget("text") == "Restarting"
    assert button(view, "Restarting…").cget("state") == "disabled"
    assert button(view, "Legacy").cget("state") == "disabled"

    view.room_actions.running = None
    view.recovery.begin_restart()
    view.update_light_buttons()
    assert view.connection_badge.cget("text") == "Check needed"
    assert button(view, "Legacy").cget("state") == "disabled"


@pytest.mark.parametrize("origin,remembered", [("home", "topic"), ("system", "commands")])
def test_contextual_status_opens_visible_lighting_recovery_without_a_room_action(view, origin, remembered):
    worker = shared_worker(view)
    view.open_page("system")
    view.choose_support(3)
    if remembered == "commands":
        view.support_step, view.support_commands_visible = 1, True
        view.render()
    assert view.support_open
    if origin == "home":
        view.open_home()
    view.recovery.mark_uncertain("An earlier result needs checking")
    assert view.recovery.settled.wait(2)
    view.light_state = "failed"
    view.update_connection_badges()
    view.connection_badge.invoke()
    view.root.update()
    assert view.page == "system"
    assert not view.support_open and not view.support_commands_visible
    assert (view.support_page, view.support_step) == (0, 0)
    assert button(view, "Check connection").cget("state") == "normal"
    assert button(view, "Restart panel").winfo_ismapped()
    assert button(view, "Shut down panel").winfo_ismapped()
    assert button(view, "Power-cycle lights").winfo_ismapped()
    assert not worker.stdin.getvalue()
    view.worker = None


def test_home_and_system_blind_status_follow_connection_permission_and_busy_state(view):
    worker = shared_worker(view)
    controls = tuple(view.blind_buttons)
    assert len(controls) == 3
    view.settings["blinds_enabled"], view.blinds_connected = False, False
    view.tick()
    assert view.blind_status_label.cget("text") == "Not connected"
    view.root.update()
    assert not any(control.winfo_ismapped() for control in controls), "one line, no dead buttons"
    view.open_page("system")
    assert "Not connected" in words(view)
    view.adapter_metadata({"blinds_connected": True})
    view.tick()
    assert "Locked in settings" in words(view)
    view.settings["blinds_enabled"] = True
    view.tick()
    assert "Ready" in words(view)
    view.pending = {"action": "blind"}
    view.tick()
    assert "Room controls busy" in words(view)
    view.pending = None
    view.open_home()
    view.root.update()
    controls = view.blind_buttons
    assert len(controls) == 3
    assert all(control.winfo_ismapped() and control.cget("state") == "normal" for control in controls)
    view.adapter_metadata({"blinds_connected": False})
    view.tick()
    assert view.blind_status_label.cget("text") == "Not connected"
    view.root.update()
    assert all(not control.winfo_ismapped() and control.cget("state") == "disabled" for control in controls)

    view.recovery.begin_write("blind-test", blind=True)
    view.recovery.finish_write("blind-test")
    view.tick()
    view.root.update()
    assert (view.root.winfo_width(), view.root.winfo_height()) == (1280, 800)
    assert view.recovery_button.winfo_ismapped()
    assert view.recovery_label.cget("text") == BLINDS_UNCONFIRMED
    assert view.recovery_label.winfo_height() >= view.recovery_label.winfo_reqheight()
    assert all(button.cget("state") == "normal" for button, _, _ in view.home_power_buttons)
    view.open_page("system")
    view.root.update()
    assert BLINDS_UNCONFIRMED in words(view)
    assert not worker.stdin.getvalue()
    view.worker = None


def test_system_shows_room_health_inline_and_checks_without_room_requests(view):
    data = {
        "state": "available", "checking": False, "can_check": True,
        "detail": "",
        "observed_at": "2026-10-30T14:00:00Z", "age_s": 120,
        "services": [{"name": "Room services", "state": "missing", "text": "Not found: Blinds, TOF"},
                     {"name": "Ceiling lights", "state": "listed", "text": "10 of 10 answering"}],
    }
    checks = []

    def refresh():
        checks.append("check")
        data.update(checking=True, can_check=False)
        return True

    def blocked(*args, **kwargs):
        pytest.fail("Viewing room health must not request hardware control")

    view.room_diagnostics = lambda: data
    view.refresh_status = refresh
    view.request = view.start_worker = blocked
    view.open_page("system")
    view.root.update()
    texts = words(view)
    assert texts[texts.index("Room services"):][:4] == ["Room services", "Not found: Blinds, TOF", "Ceiling lights", "10 of 10 answering"]
    assert "Checked 2 min ago" in texts
    data.update(state="unavailable", detail="The room computer did not answer.")
    view.refresh_page()
    assert "The room computer did not answer." in words(view)
    button(view, "Check now").invoke()
    assert checks == ["check"] and "Checking now" in words(view)
    assert button(view, "Check now").cget("state") == "disabled"
    button(view, "Check now").invoke()
    assert checks == ["check"]
    data.update(checking=False, can_check=True)
    view.refresh_page()
    assert button(view, "Check now").cget("state") == "normal"
    view.open_home()
    view.refresh_page()  # nothing of the closed page may be touched


def test_unobserved_room_health_never_invents_missing_services(view):
    view.room_diagnostics = lambda: {
        "state": "unconfigured", "checking": False, "can_check": False,
        "detail": "No approved room master is configured.",
        "observed_at": None, "age_s": None, "services": [],
    }
    view.open_page("system")
    view.root.update()
    assert "No approved room master is configured." in words(view) and "Room services" not in words(view)
    assert button(view, "Check now").cget("state") == "disabled"


def test_help_topic_opens_on_its_own_and_returns_to_system(view):
    view.open_page("system")
    view.choose_support(1)
    view.root.update()
    assert view.support_open and "Room health" not in words(view)
    view.refresh_page()  # The overview is gone; the tick must not touch it.
    button(view, "‹  Back to System").invoke()
    view.root.update()
    assert not view.support_open and "Room health" in words(view)


def test_restart_room_services_is_on_system_and_runs_weekly_only_when_quiet(view, monkeypatch):
    shared_worker(view)
    started = []
    view.room_actions = fake_room_actions(configured=True, running=None, result=None, rows=list,
                                        status={"services_age_days": 8}, progress="", reachable=True,
                                        start=lambda verb: started.append(verb) or True)
    view.recovery.path = None
    view.open_page("system")
    view.root.update()
    assert button(view, "Restart room services").cget("state") == "normal"

    quiet = SimpleNamespace(tm_hour=panel_recovery.AUTO_RESTART_HOUR, tm_yday=100)
    monkeypatch.setattr(panel_recovery, "localtime", lambda: quiet)
    view.last_touch = panel_recovery.monotonic() - panel_recovery.AUTO_RESTART_IDLE_S - 1
    assert view.auto_restart_due()
    view.settings["weekly_restart"] = False  # paused in Settings
    assert not view.auto_restart_due()
    view.settings["weekly_restart"] = True
    view.last_touch = panel_recovery.monotonic()  # someone is using the panel
    assert not view.auto_restart_due()
    view.last_touch -= panel_recovery.AUTO_RESTART_IDLE_S + 1
    view.room_actions.status = {"services_age_days": 2}
    assert not view.auto_restart_due()
    view.room_actions.status = {"services_age_days": 8}
    view.auto_restart_day = 100  # already tried tonight
    assert not view.auto_restart_due()
