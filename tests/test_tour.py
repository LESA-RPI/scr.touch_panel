"""Every tour stop and help topic keeps the panel's frame intact and draws its room picture."""

from helpers import current_scenes, shared_worker, words as page_words
from panel_guides import TOUR
from panel_twin import scene, watchers


def frame_intact(view):
    view.root.update()
    for widget in (view.rail, view.banner, view.footer, view.body):
        assert widget.winfo_exists() and widget.winfo_ismapped(), widget
    assert view.body.winfo_height() > 300


def test_every_stop_keeps_the_frame_and_draws_the_room(view):
    sizes = set()
    for topic in TOUR:
        view.go("tour/" + topic["chip"])
        frame_intact(view)
        canvas = view.twin_canvas
        assert canvas.winfo_height() > 150 and len(canvas.find_all()) > 20  # the room is actually drawn
        sizes.add((canvas.winfo_rooty(), canvas.winfo_height()))
        for _ in range(3):  # live updates and animation ticks redraw in place
            view.update_navigation_buttons()
            view.twin_refresh()
            canvas._draw()
            frame_intact(view)
    assert len(sizes) == 1, sizes  # the tabs and the room never move between stops
    for button in view.rail_buttons:
        button.invoke()
        frame_intact(view)


def test_closing_while_widgets_have_timers_destroys_everything(view):
    """A timer owned by a widget (not the root) must not leave the panel half-closed."""
    import tkinter
    view.rail_buttons[3].invoke()
    view.go("tour/Air")
    view.root.update()
    view.body.after(10000, lambda: None)  # what the old animation did
    root = view.root
    try:
        view.close("signal_15")  # the real path a deploy or reboot takes
        for _ in range(100):
            if view.closed:
                break
            root.update()
            root.after(20)
    except tkinter.TclError as error:
        raise AssertionError("close raised: %s" % error)
    try:
        alive = root.winfo_exists()
    except tkinter.TclError:
        alive = False
    assert view.closed and not alive
    root.destroy = lambda: None  # already gone; the fixture's teardown must not destroy twice


def test_the_room_is_painted_from_the_floor_up():
    """Coverage lies on the floor, so furniture, lights and sensors are always drawn over it."""
    order = ["floor", "seen", "wall", "leg", "table", "light", "device"]
    for focus in ("combo", "irma", "colour", "kinects", "air"):
        roles = [role.rstrip("123").split("-")[0].replace("sensor", "device").replace("outline", "table")
                 for role, _ in scene(focus)]
        places = [order.index(role) for role in roles if role in order]
        assert places == sorted(places), focus
        assert roles[-1] == "device", focus  # nothing ever covers the sensors
        assert all(point[2] == 0 for role, points in scene(focus) if role.startswith("seen") for point in points)


def test_touching_the_floor_says_which_sensors_see_that_spot(view):
    places, words = watchers("combo", (3.3, 1.7))
    assert places and "seen by %d of" % len(places) in words
    view.go("tour/Kinect")
    view.root.update()
    view.twin_canvas.event_generate("<ButtonPress-1>", x=view.twin_canvas.winfo_width() // 2,
                                    y=view.twin_canvas.winfo_height() // 2)
    view.root.update()
    frame_intact(view)


def test_the_current_scene_shows_on_its_card_and_the_screen_saver(view):
    shared_worker(view)
    assert current_scenes(view) == ["Fid"]
    view.show("saver")
    assert "Lights on" in page_words(view)
    view.light_state = "failed"  # old readings are never shown as current
    view.refresh_page()
    assert "Lights on" not in page_words(view) and current_scenes(view) == []
    view.worker = None
