"""Room health is the room computer's own report; checking it never controls the room."""

from helpers import set_clock
import pytest

from helpers import bare_panel, fake_room_actions
import panel_remote
from panel_control import command

CHECK = dict(id="diagnostic-check-0001", revision="current", action="refresh_status", arguments={})


@pytest.fixture
def owner(monkeypatch):
    set_clock(monkeypatch, lambda: 100.0)
    started = []
    owner = bare_panel(started=started, activity=lambda *args: None, emit=lambda *args, **kw: None, room_actions=fake_room_actions(
        reachable=True, status_observation=(80, "2026-10-30T12:00:00+00:00"),
        rows=lambda: [{"name": "Ceiling lights", "state": "listed", "text": "10 of 10 answering"}],
        start=lambda verb: started.append(verb) or True))
    owner.request = lambda *args: pytest.fail("Room checks must not dispatch device calls")
    return owner


def test_a_report_shows_its_rows_and_age(owner):
    value = owner.room_diagnostics()
    assert value["state"] == "available" and value["age_s"] == 20
    assert value["observed_at"] == "2026-10-30T12:00:00+00:00"
    assert value["services"][0]["text"] == "10 of 10 answering"
    assert not value["checking"] and value["can_check"]


def test_a_failed_check_keeps_the_last_report_and_its_age(owner):
    owner.room_actions.reachable = False
    value = owner.room_diagnostics()
    assert value["state"] == "unavailable" and value["age_s"] == 20 and value["services"]
    assert "did not answer" in value["detail"]


def test_only_one_check_runs_at_a_time(owner):
    assert owner.refresh_status() and owner.started == ["status"]
    owner.room_actions.running = "status"
    assert owner.room_diagnostics()["checking"]
    assert not owner.refresh_status() and owner.started == ["status"]


def test_without_a_room_computer_there_is_nothing_to_check(owner):
    owner.room_actions = fake_room_actions(configured=False)
    assert owner.room_diagnostics()["state"] == "unconfigured"
    assert not owner.refresh_status()


def test_the_website_can_check_while_the_panel_is_held_but_not_control(owner, monkeypatch):
    assert command(CHECK) == CHECK
    with pytest.raises(ValueError):
        command(dict(CHECK, arguments={"service": "arbitrary"}))
    owner.press_active = True
    owner.lights_on = lambda: pytest.fail("A held panel touch must still block lighting")
    monkeypatch.setattr(panel_remote, "blockers", lambda state: {
        "health": "", "lights": "The panel is busy." if state.press_active else ""})
    assert panel_remote.execute(owner, CHECK)["ok"]
    assert owner.started == ["status"] and owner.press_active is True
    with pytest.raises(RuntimeError, match="busy"):
        panel_remote.execute(owner, dict(CHECK, action="on"))


def test_open_help_topic_tick_does_not_touch_destroyed_overview_widgets(owner):
    owner.page, owner.support_open = "system", True
    owner.refresh_resources = lambda: None
    owner.update_room_diagnostics = lambda: pytest.fail("The overview is not on screen")
    owner.update_health()
