"""What the panel believes about the lights, from the answers the real light process gives."""

from helpers import RoomLights, button, panel, set_clock, widgets
from scr_touch_panel_lights import PRESETS, setter_words


def said(view):
    return view.level_text(), view.lights_said()[0], view.undo_available()


def test_the_first_reading_gives_the_level_and_the_first_change_can_be_undone(view):
    room = RoomLights(view)
    assert said(view) == ("100%", "Lights on · Fid", False)  # a reading is not a change
    view.nudge_level(-1)
    room.answer()
    level, title, undo = said(view)
    assert level != "100%" and undo
    view.open_home()
    view.root.update()
    row, = [w for w in widgets(view.body) if w.winfo_class() == "Label" and w.cget("text") == title]
    control, at = button(view, "Undo"), (row.winfo_rootx(), row.winfo_rooty())
    control.invoke()
    room.answer()
    assert said(view) == ("100%", "Lights on · Fid", False)  # undoing an undo is not offered
    view.root.update()
    assert not control.winfo_exists() and (row.winfo_rootx(), row.winfo_rooty()) == at  # nothing moves for it


def test_undo_stays_until_the_next_change_or_a_new_connection(view, monkeypatch):
    room = RoomLights(view)
    view.apply("cct", immediate=True, cct=4000, intensity=950)
    room.answer()
    level = view.level_text()
    now = panel.monotonic()
    set_clock(monkeypatch, lambda: now + 5)
    view.worker_started = view.last_heartbeat = now + 5
    assert view.undo_available()
    view.request("check")
    room.answer()
    assert view.undo_available()  # reading the lights is not a change
    view.settings["blinds_enabled"] = True
    view.request("blind", {"name": "open"})
    room.answer()
    assert view.undo_available() and view.level_text() == level  # nor is moving the blinds
    room.offline = True
    view.request("programme", {"name": "Sun"})
    room.answer()
    assert view.undo_available() and view.level_text() == level  # nor is a Sun that never started
    room.lights.baseline = None
    view.request("acquire")
    room.answer()
    assert not view.undo_available()  # Legacy or someone else may have used them


def test_undo_is_not_offered_while_the_lights_need_a_check(view):
    room = RoomLights(view)
    view.nudge_level(-1)
    room.answer()
    assert view.undo_available()
    view.recovery.mark_uncertain("Not confirmed")
    assert not view.undo_available()


def test_every_scene_is_confirmed_on_and_marked_current(view):
    room = RoomLights(view)
    for scene in ("Sat", "Gradient", "Off", "Dul", "Fid"):
        view.preset(scene)
        room.answer()
        assert (view.current_power(), view.confirmed_scene) == ("off" if scene == "Off" else "on", scene)
        for action in ("check", "programme"):  # reading them again, and Stop, find the same
            view.request(action, {"name": "Stop"} if action == "programme" else None)
            room.answer()
            assert (view.current_power(), view.confirmed_scene) == ("off" if scene == "Off" else "on", scene)


def test_a_programme_ends_undo_and_stop_reads_the_lights_again(view):
    room = RoomLights(view)
    view.apply("cct", immediate=True, cct=4000, intensity=950)
    room.answer()
    view.request("programme", {"name": "Sun"})
    room.answer()
    assert not view.undo_available() and view.level_text() == "–" and view.programme == "Sun"
    assert view.confirmed_at is None
    view.request("programme", {"name": "Stop"})
    room.answer()
    assert view.programme is None and view.level_text() != "–" and view.confirmed_at is not None
    assert view.lights_said()[0].startswith("Lights on")


def test_two_readings_that_differ_confirm_nothing(view):
    room = RoomLights(view)
    room.lights.baseline = None
    readings = iter(("Fid", "Sat"))
    call = room.room.call

    def changing(name, *args):
        if name == "get_lights":
            room.room.state = dict.fromkeys(room.room.state, setter_words(PRESETS[next(readings)]))
        return call(name, *args)
    room.lights.call = changing
    view.request("acquire")
    room.answer()
    assert view.confirmed_at is None and view.confirmed_power is None and view.level_text() == "–"
    assert view.lights_said()[0].startswith("Lights are changing")
