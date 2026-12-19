"""Undo puts back the confirmed lighting from before the last change, for 30 s."""

from test_panel_navigation import view, shared_worker, panel


def test_undo_offers_the_previous_confirmed_lighting(view):
    shared_worker(view)
    sent = []
    view.apply = lambda action, immediate=False, **arguments: sent.append((action, arguments))
    view.confirmed_scene = None
    view.remember_for_undo("check", {}, {"state": "ready", "words": [65535] * 8})
    assert view.undo_intent is None  # a reading is not a change
    view.remember_for_undo("gradient", {}, {"state": "completed"})
    assert view.undo_intent == ("channels", {"values": [100] * 8})
    view.open_home()
    view.root.update()
    view.refresh_confirmation_age()
    undo = view.light_feedback_card._undo
    top = view.light_feedback_card.winfo_rooty()
    assert undo.winfo_manager()
    undo.invoke()
    assert sent == [("channels", {"values": [100] * 8})]
    view.remember_for_undo("channels", {"values": [100] * 8}, {"state": "completed"})
    assert view.undo_intent is None  # undoing an undo is not offered
    view.refresh_confirmation_age()
    view.root.update()
    assert not undo.winfo_manager() and view.light_feedback_card.winfo_rooty() == top


def test_undo_expires(view):
    shared_worker(view)
    view.room_intent = ("gradient", {})
    view.remember_for_undo("cct", {"cct": 4000, "intensity": 50}, {"state": "completed"})
    view.undo_until = panel.monotonic() - 1
    view.open_home()
    view.root.update()
    view.refresh_confirmation_age()
    assert not view.light_feedback_card._undo.winfo_manager()


def test_a_programme_or_scene_ends_undo(view):
    shared_worker(view)
    view.room_intent = ("gradient", {})
    view.remember_for_undo("cct", {"cct": 4000, "intensity": 50}, {"state": "completed"})
    assert view.undo_available()
    view.remember_for_undo("programme", {"name": "Sun"}, {"state": "completed"})
    assert not view.undo_available() and view.undo_intent is None
