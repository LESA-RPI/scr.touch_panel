"""Visible binary choices and longer menus keep saved values and room guards."""

import pytest
from helpers import panel, shared_worker, widgets


def select(view, title, label):
    """Open the menu beside this title and choose."""
    words, = [w for w in widgets(view.body) if isinstance(w, panel.tk.Label) and w.cget("text") == title]
    menu, = [w for w in widgets(words.master.master) if isinstance(w, panel.tk.Menubutton)]
    assert menu.winfo_ismapped() and menu.winfo_height() >= 44
    options = menu["menu"] if isinstance(menu["menu"], panel.tk.Menu) else menu.nametowidget(menu["menu"])
    index, = [i for i in range(options.index("end") + 1) if options.entrycget(i, "label") == label]
    options.invoke(index)
    view.root.update()


def texts(view):
    return [w.cget("text") for w in widgets(view.body) if isinstance(w, panel.tk.Label)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_visible_binary_choices_and_longer_menus_save_without_room_requests(view, theme):
    def blocked(*args, **kwargs):
        pytest.fail("Preference selection must not request room equipment")

    view.request = view.start_worker = blocked
    view.choose("theme", theme)
    view.go("settings/preferences")
    view.root.update()
    assert "Light from" not in texts(view)
    select(view, "Theme", "Automatic")
    assert view.settings["theme"] == "auto" and "Light from" in texts(view)
    select(view, "Theme", "Light")
    assert view.settings["theme"] == "light" and "Light from" not in texts(view)
    select(view, "Time format", "12-hour")
    select(view, "Temperature", "Celsius (°C)")
    assert view.settings["clock_format"] == "12" and view.settings["temperature_unit"] == "c"
    select(view, "Screen saver", "15 minutes")
    select(view, "Blinds on Home", "Hidden")
    assert view.settings["idle_timeout"] == 900 and view.settings["home_blinds"] is False


def test_explicit_blind_permission_action_requires_a_connected_adapter(view):
    shared_worker(view)
    requests = []
    view.request = lambda *args: requests.append(args)
    view.go("settings/preferences")
    view.root.update()

    def shown():
        return "Blind movement" in texts(view)

    assert not shown() and view.settings["blinds_enabled"]
    view.adapter_metadata({"blinds_connected": True})
    view.root.update()
    assert shown()
    select(view, "Blind movement", "Locked")
    assert not view.settings["blinds_enabled"]
    select(view, "Blind movement", "Allowed")
    assert view.settings["blinds_enabled"]
    view.adapter_metadata({"blinds_connected": False})
    view.root.update()
    assert not shown() and not requests
    view.worker = None
