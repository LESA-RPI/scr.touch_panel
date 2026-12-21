"""The Power page: a week of readings, two outlets, and restarting the room computer."""

import json
from types import SimpleNamespace

from helpers import button, fake_room_actions, shared_worker
from panel_room_power import KEEP, STEP_S, PowerHistory
import panel_recovery

STATUS = {"result": "status", "power": {"watts": 160, "outlets": {"Lights": True, "TOF sensors": False, "HVAC": True}},
          "uptime_days": 56, "can_restart_computer": True}


def test_readings_become_quarter_hour_averages_and_a_week_is_kept(tmp_path):
    now = [STEP_S * 1000000.0]
    path = tmp_path / "power-history.json"
    history = PowerHistory(str(path), clock=lambda: now[0])
    assert "No readings yet" in history.charts()[0]["summary"]
    history.add(100)
    history.add(200)  # the same quarter hour
    history.save.thread.join(5)
    now[0] += 2 * STEP_S
    history.add(300)
    day, week = history.charts()
    assert day["points"][-3:] == [150, None, 300] and len(day["points"]) == 96
    assert week["points"][-1] == 225 and len(week["points"]) == 168
    assert day["top"] == 300 and day["summary"] == "150 to 300 W, average 225 W"
    history.save.thread.join(5)
    again = PowerHistory(str(path), clock=lambda: now[0])
    assert again.charts() == history.charts()
    now[0] += KEEP * STEP_S
    again.add(50)
    assert list(again.points.values()) == [[50.0, 1]]


def test_a_damaged_file_starts_a_new_history(tmp_path):
    path = tmp_path / "power-history.json"
    for text in ("{", "[]", '{"a": [1, 2]}', '{"5": 3}'):
        path.write_text(text)
        assert PowerHistory(str(path)).points == {}


def ready(view, status=STATUS):
    shared_worker(view)
    started = []
    view.room_actions = fake_room_actions(status=status, reachable=True, clock=panel_recovery.monotonic, status_at=1.0,
                                          status_observation=(panel_recovery.monotonic(), "now"),
                                          start=lambda verb: started.append(verb) or True)
    view.open_page("power")
    view.root.update()
    return started


def confirm(view, text):
    dialog, = [w for w in view.root.winfo_children() if hasattr(w, "_buttons")]
    assert dialog._buttons[1].cget("text") == text
    return dialog


def test_an_outlet_is_switched_only_after_the_confirmation(view):
    started = ready(view)
    button(view, "Turn HVAC off").invoke()
    assert started == []
    confirm(view, "Turn HVAC off")._buttons[0].invoke()  # Cancel
    assert started == []
    button(view, "Turn TOF sensors on").invoke()
    confirm(view, "Turn TOF sensors on")._buttons[1].invoke()
    assert started == ["outlet-tof-on"]
    view.room_actions.running = "outlet-tof-on"
    view.update_power_page()
    assert button(view, "Switching…").cget("state") == "disabled"
    assert button(view, "Turn HVAC off").cget("state") == "disabled"


def test_without_a_reading_nothing_can_be_switched(view):
    started = ready(view, status=None)
    assert button(view, "HVAC").cget("state") == "disabled"
    assert button(view, "Restart room computer").cget("state") == "disabled"
    view.outlet_pressed("HVAC")
    assert started == [] and not view.dialog_open()


def test_the_room_computer_restart_waits_for_a_tick_and_needs_setup(view):
    ready(view)
    view.restart_lights_blocker = lambda: None
    view.update_power_page()
    asked = []
    view.confirm_restart_lights = asked.append
    button(view, "Restart room computer").invoke()
    dialog = confirm(view, "Restart room computer")
    view.root.update()
    assert dialog._buttons[1].cget("state") == "disabled"
    button(view, "  I have stopped any recording or experiment").invoke()
    dialog._buttons[1].invoke()
    assert asked == ["restart-computer"]
    view.room_actions.status = dict(STATUS, can_restart_computer=False)
    view.update_power_page()
    assert button(view, "Restart room computer").cget("state") == "disabled"


def test_room_services_start_once_the_computer_is_back(remote_owner, monkeypatch):
    now, started, said = [1000.0], [], []
    monkeypatch.setattr(panel_recovery, "monotonic", lambda: now[0])
    owner = remote_owner
    owner.lighting_feedback, owner.update_light_buttons, owner.refresh_room_views = said.append, lambda: None, lambda: None
    result = {"verb": "restart-computer", "result": "done", "detail": "The room computer is restarting."}
    owner.room_actions = actions = SimpleNamespace(
        configured=True, running=None, status=dict(STATUS), status_at=900.0, reachable=True, progress="", result=None,
        clock=lambda: now[0], due=lambda: False, start=lambda verb: started.append(verb) or True, poll=lambda: result)
    owner.poll_room_actions()
    assert owner.restart_in_progress() and actions.status is None
    actions.poll = lambda: None
    owner.poll_room_actions()
    assert started == []  # it needs a moment to go down first
    now[0] += 41
    owner.poll_room_actions()
    assert started == ["status"]
    actions.status = {"uptime_days": 0, "ros_master": True}  # answered before it went down
    actions.status_at = now[0]
    owner.poll_room_actions()
    assert started == ["status"]
    actions.status = {"uptime_days": 0, "ros_master": False}
    owner.poll_room_actions()
    assert started == ["status", "restart-services"] and owner.restart_verb == "restart-services"
    assert owner.computer_back_by is None
    owner.computer_back_by = now[0] - 1
    owner.poll_room_actions()
    assert "did not come back" in said[-1] and owner.computer_back_by is None


def test_both_front_ends_show_the_same_power_page(view):
    ready(view)
    shown = json.loads(json.dumps(view.room_power()))
    assert shown["now"] == "160 W now" and shown["computer"] == "On for 56 days"
    assert shown["outlets"][2] == {"name": "TOF sensors", "on": False}
    assert [chart["title"] for chart in shown["charts"]] == ["Last 24 hours", "Last 7 days"]
