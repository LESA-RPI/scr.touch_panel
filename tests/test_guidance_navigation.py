"""Help and Tour: their buttons open pages, and coming back finds the tab that was left."""

import pytest

from panel_pages import ADDRESSES, TABS, Page
from scr_touch_panel_lights import PRESETS
from helpers import button, shared_worker, shown

LIGHT_STOP = "tour/Lights"


def test_every_page_button_opens_its_page_and_help_opens_where_it_was_left(view):
    for address in [address for address in ADDRESSES if address.startswith("help")]:
        page = Page(view)
        steps = [action for block in view.describe(address) for action in str(block).split("'go': '")[1:]]
        for target in {step.split("'")[0] for step in steps} - {"legacy"}:
            view.go(address)
            view.go(target)
            view.root.update()
            assert view.showing(target), target
            view.go("home")
            view.rail_buttons[2].invoke()
            assert view.address().split("/")[0] == "help"
        assert page.step(None) is None


def test_coming_back_finds_the_same_tab(view):
    for name, parts in TABS.items():
        view.go(name + "/" + parts[2][1])
        view.open_home()
        view.go(name)
        view.root.update()
        assert view.address() == name + "/" + parts[2][1]


def test_tour_light_actions_use_the_shared_requests(view):
    shared_worker(view)
    requests = []
    view.request = lambda action, arguments=None: requests.append((action, arguments)) or True
    view.go(LIGHT_STOP)
    view.root.update()
    assert not requests  # Opening the story never operates the lights.
    for control in shown(view, "Lights on", "Show Gradient"):
        view.light_state = "ready"  # Each mock request has received its confirmation.
        view.refresh_page()
        assert control.cget("state") == "normal"
        control.invoke()
    assert requests == [("channels", {"values": list(PRESETS["Fid"])}), ("gradient", {})]
    button(view, "Go to Lights").invoke()
    view.root.update()
    assert view.page == "lights" and len(requests) == 2  # A page link never sends a lighting command.
    view.worker = None


@pytest.mark.parametrize("guard", ["failed", "ownership", "unsupported-gradient"])
def test_tour_light_actions_keep_the_guards(view, guard):
    shared_worker(view)
    if guard == "failed":
        view.light_state = "failed"
    elif guard == "ownership":
        view.recovery.mark_uncertain("An earlier test result was not confirmed")
    else:
        view.light_capabilities["gradient"] = False
    requests = []
    view.request = lambda *args: requests.append(args) or True
    view.go(LIGHT_STOP)
    view.root.update()
    # The tour never repairs lights itself; it always offers the way to the Lights page.
    assert button(view, "Go to Lights").cget("state") == "normal"
    for control in shown(view, "Lights on", "Show Gradient"):
        if guard != "unsupported-gradient" or control.cget("text") == "Show Gradient":
            assert control.cget("state") == "disabled"
            control.invoke()
    assert not requests
    view.worker = None


def test_every_page_survives_updates(view):
    """Opening any page must not break the updates behind it."""
    for address in ADDRESSES + list(TABS):
        view.go(address)
        view.root.update()
        view.refresh_page()
