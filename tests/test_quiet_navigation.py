"""Primary touch destinations stay put; focus and confirmation stay explicit."""

from test_panel_navigation import view


def test_primary_navigation_keeps_its_touch_positions(view):
    view.root.update()
    buttons = (view.home_button, view.lights_button, view.guide_button, view.settings_button)
    positions = [(b.winfo_rootx(), b.winfo_rooty(), b.winfo_width(), b.winfo_height()) for b in buttons]
    for action in (view.open_guide, view.open_lighting, view.open_settings, view.open_home):
        action()
        view.root.update()
        assert all(b.winfo_ismapped() for b in buttons)
        assert [(b.winfo_rootx(), b.winfo_rooty(), b.winfo_width(), b.winfo_height()) for b in buttons] == positions
    assert view.page_title.cget("text") == "Smart Conference Room"


def test_keyboard_focus_is_visible_without_touch_halo_or_touch_guard_changes(view):
    button = view.home_button
    button.focus_force()
    view.root.update()
    view.press_active = True
    view.button_focus(True)
    assert button.cget("highlightcolor") == view.ink
    view.button_focus(False)
    assert button.cget("highlightcolor") == button.cget("bg")
    assert view.press_active is True
    view.press_active = False
