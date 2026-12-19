"""Room diagnostics reuses the System tool and the existing read-only check."""

from types import SimpleNamespace

import pytest


from test_panel_navigation import panel, view, shared_worker
import panel_recovery  # noqa: E402  (app/ is on the path after the import above)


def widgets(parent):
    yield parent
    for child in parent.winfo_children():
        yield from widgets(child)


def button(view, text):
    found, = [w for w in widgets(view.body)
              if isinstance(w, panel.tk.Button) and w.cget("text") == text]
    return found


def test_restart_lights_dialog_requires_confirmation_and_rechecks_the_slot(view):
    shared_worker(view)
    view.room_actions = SimpleNamespace(configured=True, running=None, result=None, rows=list)
    view.recovery.path = None
    started = []
    view.room_actions.start = lambda verb: started.append(verb) or True
    view.open_advanced("system")

    def open_dialog():
        view.restart_button.invoke()
        dialog = view.root.grab_current()
        assert dialog.title() == "Restart lights?"
        assert view.recovery.restart_pending is False and started == []
        assert any(isinstance(widget, panel.tk.Label) and widget.cget("text") ==
                   "The room's light service restarts. If a light is not answering, the ceiling lights are also switched off and on, and the room is dark for about a minute. The panel then checks the lights."
                   for widget in widgets(dialog))
        return {widget.cget("text"): widget for widget in widgets(dialog) if isinstance(widget, panel.tk.Button)}

    open_dialog()["Cancel"].invoke()
    assert view.root.grab_current() is None
    confirm = open_dialog()["Restart lights"]
    view.room_actions.running = "status"
    confirm.invoke()
    assert started == [] and not view.recovery.restart_pending
    assert "room status check is running" in view.recovery_label.cget("text")
    view.room_actions.running = None
    view.update_recovery_view()
    open_dialog()["Restart lights"].invoke()
    assert started == ["restart-lights"] and view.recovery.restart_pending


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_restart_and_legacy_controls_show_current_blocker_at_panel_size(view, theme):
    shared_worker(view)
    view.choose_theme(theme)
    view.room_actions = SimpleNamespace(configured=True, running="status", progress="",
                                        result=None, rows=list)
    view.open_advanced("system")
    view.root.update()
    assert (view.root.winfo_width(), view.root.winfo_height()) == (1280, 800)
    assert view.restart_button.winfo_ismapped() and view.restart_button.cget("state") == "disabled"
    assert "room status check is running" in view.recovery_label.cget("text")
    assert view.legacy_button.cget("state") == "normal"

    view.room_actions.running = "restart-lights"
    view.update_light_buttons()
    assert view.connection_text.get() == "Restarting"
    chip = view.connection_badge
    assert chip.cget("text") == "Restarting" and chip.cget("fg") == panel.THEMES[theme]["warning"]
    assert view.restart_button.cget("text") == "Restarting…" and view.restart_button.cget("state") == "disabled"
    for legacy in (view.legacy_button, view.original_fallback_button):
        assert legacy.winfo_ismapped() and legacy.cget("state") == "disabled"
        assert legacy.cget("text") in ("Legacy", "Open Legacy app")  # reason is in the status line

    view.room_actions.running = None
    view.recovery.begin_restart()
    view.update_light_buttons()
    view.root.update_idletasks()
    assert view.connection_text.get() == "Check needed"
    blinds = view.system_blind_status_label
    assert blinds.winfo_ismapped() and blinds.winfo_reqwidth() <= blinds.winfo_width()
    for legacy in (view.legacy_button, view.original_fallback_button):
        assert legacy.cget("state") == "disabled" and legacy.cget("text") in ("Legacy", "Open Legacy app")
        assert legacy.winfo_reqwidth() <= legacy.winfo_width()


@pytest.mark.parametrize("origin,remembered", [("home", "topic"), ("system", "commands")])
def test_contextual_status_opens_visible_lighting_recovery_without_a_room_action(view, origin, remembered):
    worker = shared_worker(view)
    view.open_advanced("system")
    view.choose_support(3)
    if remembered == "commands":
        view.support_step, view.support_commands_visible = 1, True
        view.rebuild_advanced_detail()
    assert view.support_open
    if origin == "home":
        view.open_home()
    view.recovery.mark_uncertain("An earlier result needs checking")
    assert view.recovery.settled.wait(2)
    view.light_state = "failed"
    view.update_connection_badges()
    view.connection_badge.invoke()
    view.root.update()
    assert view.mode == "health" and view.advanced_page == "system"
    assert not view.support_open and not view.support_commands_visible
    assert (view.support_page, view.support_step) == (0, 0)
    assert view.recovery_button.winfo_ismapped()
    assert view.recovery_button.cget("text") == "Check connection"
    assert view.recovery_button.cget("state") == "normal"
    assert button(view, "Restart panel").winfo_ismapped()
    assert button(view, "Shut down").winfo_ismapped()
    assert button(view, "Open Legacy app").winfo_ismapped()
    assert not worker.stdin.getvalue()
    view.worker = None


def test_home_and_system_blind_status_follow_connection_permission_and_busy_state(view):
    worker = shared_worker(view)
    controls = tuple(view.blind_buttons)
    assert len(controls) == 3
    view.blinds_enabled, view.blinds_connected = False, False
    view.tick()
    assert view.blind_status_label.cget("text") == "Not connected"
    view.root.update()
    assert not any(control.winfo_ismapped() for control in controls), "one line, no dead buttons"
    view.open_advanced("system")
    assert view.system_blind_status_label.cget("text") == "Blinds · Not connected"
    view.adapter_metadata({"blinds_connected": True})
    view.tick()
    assert view.system_blind_status_label.cget("text") == "Blinds · Locked in settings"
    view.blinds_enabled = True
    view.tick()
    assert view.system_blind_status_label.cget("text") == "Blinds · Ready"
    view.pending = {"action": "blind"}
    view.tick()
    assert view.system_blind_status_label.cget("text") == "Blinds · Room controls busy"
    view.pending = None
    view.open_home()
    view.root.update()
    assert tuple(view.blind_buttons) == controls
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
    assert view.recovery_label.cget("text") == panel.BLINDS_UNCONFIRMED
    assert view.recovery_label.winfo_height() >= view.recovery_label.winfo_reqheight()
    assert all(button.cget("state") == "normal" for button, _, _ in view.home_power_buttons)
    view.open_advanced("system")
    view.root.update()
    assert view.system_blind_status_label.cget("text") == panel.BLINDS_UNCONFIRMED
    assert view.system_blind_status_label.winfo_height() >= view.system_blind_status_label.winfo_reqheight()
    assert not worker.stdin.getvalue()
    view.worker = None


def test_system_shows_room_health_inline_and_checks_without_room_requests(view):
    data = {
        "state": "available", "checking": False, "can_check": True,
        "detail": "Advertised room services were observed.",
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
    view.open_advanced("system")
    view.root.update()
    assert view.diagnostics_rows.winfo_ismapped()
    texts = [w.cget("text") for w in widgets(view.diagnostics_rows) if isinstance(w, panel.tk.Label) and w.winfo_ismapped()]
    assert texts == ["Room services", "Not found: Blinds, TOF", "Ceiling lights", "10 of 10 answering"]
    assert "2 min ago" in view.diagnostics_age.cget("text")
    data.update(state="unavailable", detail="Latest check failed. Showing the last successful service results.")
    view.update_health()
    assert "Latest check failed" in view.diagnostics_message.cget("text")
    view.diagnostics_check.invoke()
    assert checks == ["check"]
    view.update_health()
    assert view.diagnostics_check.cget("state") == "disabled"
    assert "Checking now" in view.diagnostics_message.cget("text")
    view.diagnostics_check.invoke()
    assert checks == ["check"]
    view.root.update()
    for label in widgets(view.body):
        if isinstance(label, panel.tk.Label) and label.winfo_ismapped():
            assert label.winfo_height() >= label.winfo_reqheight()
            assert label.winfo_rooty() + label.winfo_height() <= view.root.winfo_rooty() + 800
    data.update(checking=False, can_check=True)
    view.update_health()
    assert view.diagnostics_check.cget("text") == "Check now"
    view.open_home()
    view.open_advanced("system")
    view.root.update()
    view.update_health()  # Reopening must not access destroyed labels.


def test_unobserved_room_health_never_invents_missing_services(view):
    view.room_diagnostics = lambda: {
        "state": "unconfigured", "checking": False, "can_check": False,
        "detail": "No approved room master is configured.",
        "observed_at": None, "age_s": None, "services": [],
    }
    view.open_advanced("system")
    view.update_health()
    view.root.update()
    assert view.diagnostics_age.cget("text") == "Not checked yet"
    assert view.diagnostics_check.cget("state") == "disabled"
    labels = [w.cget("text") for w in widgets(view.diagnostics_rows)
              if isinstance(w, panel.tk.Label) and w.winfo_ismapped()]
    assert labels == ["Not checked yet."]


def test_help_topic_opens_on_its_own_and_returns_to_system(view):
    view.open_advanced("system")
    view.choose_support(1)
    view.root.update()
    assert view.support_open and not view.diagnostics_rows.winfo_exists() or not view.diagnostics_rows.winfo_ismapped()
    view.update_health()  # The overview's labels are gone; the tick must not touch them.
    button(view, "‹  Back to System").invoke()
    view.root.update()
    assert not view.support_open and view.diagnostics_rows.winfo_ismapped()


def test_restart_room_services_is_on_system_and_runs_weekly_only_when_quiet(view, monkeypatch):
    shared_worker(view)
    started = []
    view.room_actions = SimpleNamespace(configured=True, running=None, result=None, rows=list,
                                        status={"services_age_days": 8}, progress="",
                                        start=lambda verb: started.append(verb) or True)
    view.recovery.path = None
    view.open_advanced("system")
    view.root.update()
    assert view.services_button.winfo_ismapped() and view.services_button.cget("state") == "normal"

    quiet = SimpleNamespace(tm_hour=panel_recovery.AUTO_RESTART_HOUR, tm_yday=100)
    monkeypatch.setattr(panel_recovery, "localtime", lambda: quiet)
    view.last_touch = panel_recovery.monotonic() - panel_recovery.AUTO_RESTART_IDLE_S - 1
    assert view.auto_restart_due()
    view.last_touch = panel_recovery.monotonic()  # someone is using the panel
    assert not view.auto_restart_due()
    view.last_touch -= panel_recovery.AUTO_RESTART_IDLE_S + 1
    view.room_actions.status = {"services_age_days": 2}
    assert not view.auto_restart_due()
    view.room_actions.status = {"services_age_days": 8}
    view.auto_restart_day = 100  # already tried tonight
    assert not view.auto_restart_due()
