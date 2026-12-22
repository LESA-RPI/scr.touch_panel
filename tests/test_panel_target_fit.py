"""Keep recovery and guide touch targets usable with the cabinet's font metrics."""

import pytest
from types import SimpleNamespace

from panel_pages import ADDRESSES
from helpers import panel, shown, widgets, words


def visible_buttons(view):
    return [w for parent in (view.body, view.footer) for w in widgets(parent)
            if isinstance(w, panel.tk.Button) and w.winfo_ismapped()]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_everything_to_press_is_large_enough_on_every_page(view, theme):
    view.choose("theme", theme)
    for address in ADDRESSES:
        view.go(address)
        view.root.update()
        for button in visible_buttons(view):
            assert button.winfo_height() >= 44, (address, button.cget("text"))


def test_home_says_why_the_blinds_cannot_move_and_always_offers_the_check(view):
    view.args.live_lights = True
    view.light_state = "disconnected"
    view.confirmed_light, view.confirmed_at = "Fid", panel.monotonic()
    view.recovery.mark_uncertain("A previous test result was not confirmed")
    view.light_state = "failed"
    for enabled, connected, reason in ((False, False, "Not connected"), (True, False, "Not connected"),
                                       (True, True, "Check the lights first")):
        view.settings["blinds_enabled"] = enabled
        view.blinds_connected = view.worker_ready = connected
        view.worker = SimpleNamespace(poll=lambda: None, stdin=SimpleNamespace(closed=False)) if connected else None
        view.refresh_page()
        view.root.update()
        assert reason in words(view)
        shown(view, "Check connection")
    view.worker = None
