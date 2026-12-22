"""Undo puts back the confirmed lighting from before the last change, until the next change."""

from helpers import button, panel, set_clock, shared_worker, widgets


def test_undo_offers_the_previous_confirmed_lighting(view):
    shared_worker(view)
    sent = []
    view.apply = lambda action, immediate=False, **arguments: sent.append((action, arguments))
    view.confirmed_scene, view.light_message = None, "Lighting ready."
    view.remember_for_undo("check", {}, {"state": "ready", "words": [65535] * 8})
    assert view.undo_intent is None  # a reading is not a change
    view.remember_for_undo("gradient", {}, {"state": "completed"})
    assert view.undo_intent == ("channels", {"values": [100] * 8})
    view.open_home()
    view.root.update()
    view.refresh_page()
    title, = [w for w in widgets(view.body) if w.winfo_class() == "Label" and w.cget("text") == "Lights on · Fid"]
    undo, at = button(view, "Undo"), (title.winfo_rootx(), title.winfo_rooty())
    undo.invoke()
    assert sent == [("channels", {"values": [100] * 8})]
    view.remember_for_undo("channels", {"values": [100] * 8}, {"state": "completed"})
    assert view.undo_intent is None  # undoing an undo is not offered
    view.refresh_page()
    view.root.update()
    assert not undo.winfo_exists() and (title.winfo_rootx(), title.winfo_rooty()) == at  # nothing moves for it


def test_undo_stays_until_the_next_change_or_a_new_connection(view, monkeypatch):
    shared_worker(view)
    view.room_intent = ("gradient", {})
    view.remember_for_undo("cct", {"cct": 4000, "intensity": 50}, {"state": "completed"})
    now = panel.monotonic()
    set_clock(monkeypatch, lambda: now + 5)
    view.worker_started = view.last_heartbeat = now + 5
    assert view.undo_available()
    view.remember_for_undo("check", {}, {"state": "checked", "stable": True, "words": [0] * 8})
    assert view.undo_available()  # reading the lights is not a change
    view.remember_for_undo("acquire", {}, {"state": "ready", "words": [0] * 8})
    assert not view.undo_available()  # Legacy or someone else may have used them


def test_a_programme_or_scene_ends_undo(view):
    shared_worker(view)
    view.room_intent = ("gradient", {})
    view.remember_for_undo("cct", {"cct": 4000, "intensity": 50}, {"state": "completed"})
    assert view.undo_available()
    view.remember_for_undo("programme", {"name": "Sun"}, {"state": "completed"})
    assert not view.undo_available() and view.undo_intent is None
