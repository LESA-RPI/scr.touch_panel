"""Room diagnostics reuses the System tool and the existing read-only check."""

import pytest

from test_panel_navigation import panel, view, shared_worker


def widgets(parent):
    yield parent
    for child in parent.winfo_children():
        yield from widgets(child)


def button(view, text):
    found, = [w for w in widgets(view.body)
              if isinstance(w, panel.tk.Button) and w.cget("text") == text]
    return found


@pytest.mark.parametrize("origin", ["home", "system"])
@pytest.mark.parametrize("remembered", ["topic", "commands"])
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
    view.connection_badges[0][0].invoke()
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
    assert not worker.stdin.getvalue()
    view.worker = None


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_system_shows_room_health_inline_and_checks_without_room_requests(view, theme):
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
    view.choose_theme(theme)
    view.open_advanced("system")
    view.root.update()
    assert view.diagnostics_rows.winfo_ismapped()
    texts = [w.cget("text") for w in widgets(view.diagnostics_rows) if isinstance(w, panel.tk.Label)]
    assert texts == ["Room services", "Not found: Blinds, TOF", "Ceiling lights", "10 of 10 answering"]
    assert "2 minutes ago" in view.diagnostics_age.cget("text")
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
              if isinstance(w, panel.tk.Label)]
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
