"""Guide shortcuts are navigation only and keep the place the visitor left."""

import pytest

from test_panel_navigation import view, shared_worker
from panel_guides import DEMO
from scr_touch_panel_lights import PRESETS


def widgets(parent):
    yield parent
    for child in parent.winfo_children():
        yield from widgets(child)


PAGES = {"home": ("room", None), "lights": ("room", "lighting"), "system": ("health", "system"),
         "screen": ("settings", "screen"), "about": ("about", "about")}


@pytest.mark.parametrize("index", [i for i, topic in enumerate(DEMO) if topic.get("steps")])
def test_help_step_buttons_open_pages_and_return_to_same_topic(view, index):
    for text, action in DEMO[index]["steps"]:
        if action not in PAGES:
            continue
        view.choose_guide(index)
        view.root.update()
        label = view.step_action(action)[0]
        button = [w for w in widgets(view.body) if w.winfo_class() == "Button" and w.cget("text") == label][0]
        button.invoke()
        view.root.update()
        mode, page = PAGES[action]
        assert view.mode == mode and getattr(view, "advanced_page", None) == page
        view.open_guide()
        view.root.update()
        assert view.mode == "guide" and view.guide_page == index
    view.choose_guide(index)
    view.open_home()
    view.guide_button.invoke()
    view.root.update()
    assert view.mode == "guide" and view.guide_page == index
    view.guide_button.invoke()
    view.root.update()
    assert view.mode == "guide" and view.guide_page == -1
    view.choose_guide(index)
    view.root.update()
    all_topics, = [w for w in widgets(view.footer)
                   if w.winfo_class() == "Button" and w.cget("text") == "All help topics"]
    all_topics.invoke()
    view.root.update()
    assert view.guide_page == -1


def test_tour_is_its_own_rail_item(view):
    view.tour_button.invoke()
    view.root.update()
    assert view.mode == "guide" and view.guide_family == "tour" and view.page_title.cget("text") == "Room tour"
    stop = next(i for i, topic in enumerate(DEMO) if topic["section"] == "room")
    view.choose_guide(stop)
    view.guide_button.invoke()
    view.root.update()
    assert view.guide_family == "help" and view.guide_page == -1


def test_guide_light_actions_keep_shared_requests_and_one_feedback_card(view):
    shared_worker(view)
    requests = []
    view.request = lambda action, arguments=None: requests.append((action, arguments)) or True
    view.choose_guide(next(i for i, topic in enumerate(DEMO) if topic.get("actions")))
    view.root.update()
    assert not requests  # Opening the story never operates the lights.
    assert len(view.light_buttons) == 2
    assert len([w for w in widgets(view.body)
                if w.winfo_class() == "Button" and w.cget("text") == "Check connection"]) == 1
    view.lighting_feedback("Light settings confirmed.")
    view.root.update()
    action = view.light_buttons[0]
    readback_gap = view.light_feedback_card._detail.winfo_rooty() - (action.winfo_rooty() + action.winfo_height())
    assert 0 <= readback_gap <= 24
    for button in view.light_buttons:
        view.light_state = "ready"  # Each mock request has received its confirmation.
        view.update_light_buttons()
        assert button.cget("state") == "normal"
        button.invoke()
    assert requests == [("channels", {"values": list(PRESETS["Fid"])}), ("gradient", {})]
    lighting, = [w for w in widgets(view.body)
                 if w.winfo_class() == "Button" and w.cget("text") == "Go to Lights  ›"]
    assert lighting not in view.light_buttons and lighting.winfo_height() >= 44
    lighting.invoke()
    view.root.update()
    assert view.advanced_page == "lighting"
    assert len(requests) == 2  # The adjacent page link never sends a lighting command.
    view.worker = None


@pytest.mark.parametrize("guard", ["failed", "ownership", "unsupported-gradient"])
def test_guide_light_actions_retain_control_and_capability_guards(view, guard):
    shared_worker(view)
    if guard == "failed":
        view.light_state = "failed"
    elif guard == "ownership":
        view.recovery.mark_uncertain("An earlier test result was not confirmed")
    else:
        view.light_capabilities["gradient"] = False
    requests = []
    view.request = lambda *args: requests.append(args) or True
    view.choose_guide(next(i for i, topic in enumerate(DEMO) if topic.get("actions")))
    view.root.update()
    assert len(view.light_buttons) == 2
    assert view.light_feedback_card.winfo_height() >= view.light_feedback_card.winfo_reqheight()
    assert all(w.winfo_height() >= 44 for w in widgets(view.body)
               if w.winfo_class() == "Button" and w.winfo_ismapped())
    recovery = view.recovery_snapshot()
    if recovery["can_check"] and recovery["status"] not in ("normal", "writing"):
        assert view.recovery_button.winfo_ismapped() and view.recovery_button.winfo_height() >= 44
    for index, button in enumerate(view.light_buttons):
        disabled = guard != "unsupported-gradient" or index == 1
        assert button.cget("state") == ("disabled" if disabled else "normal")
        if disabled:
            button.invoke()
    assert not requests
    view.worker = None


def test_every_help_topic_survives_a_recovery_update(view):
    """Opening any topic must not break the lighting status updates behind it."""
    for index, topic in enumerate(DEMO):
        view.choose_guide(index)
        view.root.update()
        view.update_recovery_view()
        view.update_light_buttons()
        view.refresh_confirmation_age()
