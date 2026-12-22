"""Every tour stop and help topic keeps the panel's frame intact and draws its room picture."""

from helpers import shared_worker, words as page_words
from panel_guides import DEMO
from panel_twin import scene, watchers


def frame_intact(view):
    view.root.update()
    for widget in (view.rail, view.banner, view.footer, view.body):
        assert widget.winfo_exists() and widget.winfo_ismapped(), widget
    assert view.body.winfo_height() > 300


def test_every_stop_and_topic_keeps_rail_header_and_room(view):
    view.tour_button.invoke()
    frame_intact(view)
    for index, topic in enumerate(DEMO):
        if topic["section"] == "room":
            view.open_tour()
            view.choose_guide(index)
        else:
            view.open_guide()
            view.choose_guide(index)
        frame_intact(view)
        if topic["section"] == "room":
            canvas = view.twin_canvas
            assert canvas.winfo_exists() and canvas.winfo_height() > 150
            assert len(canvas.find_all()) > 20  # the room is actually drawn
            for _ in range(3):  # live updates and animation ticks redraw in place
                view.update_navigation_buttons()
                view.twin_refresh()
                canvas._draw()
                frame_intact(view)


def test_tour_chips_never_move_between_stops(view):
    view.tour_button.invoke()
    places = set()
    for i, topic in enumerate(DEMO):
        if topic["section"] == "room":
            view.choose_guide(i)
            view.root.update()
            chip = next(w for w in view.body.winfo_children() if w.winfo_class() == "Frame")
            places.add((chip.winfo_rooty(), view.twin_canvas.winfo_height()))
    assert len(places) == 1, places


def test_tour_chips_next_and_rail_round_trip(view):
    view.tour_button.invoke()
    view.root.update()
    stops = [i for i, t in enumerate(DEMO) if t["section"] == "room"]
    for _ in stops[1:]:
        view.choose_guide(stops[stops.index(view.guide_page) + 1])
        frame_intact(view)
    assert view.guide_page == stops[-1]
    for button in (view.home_button, view.lights_button, view.guide_button, view.tour_button, view.settings_button):
        button.invoke()
        frame_intact(view)


def test_closing_while_widgets_have_timers_destroys_everything(view):
    """A timer owned by a widget (not the root) must not leave the panel half-closed."""
    import tkinter
    view.tour_button.invoke()
    view.choose_guide(next(i for i, t in enumerate(DEMO) if t.get("twin") == "air"))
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
    view.open_tour()
    view.choose_guide(next(i for i, topic in enumerate(DEMO) if topic.get("chip") == "Kinect"))
    view.root.update()
    view.twin_canvas.event_generate("<ButtonPress-1>", x=view.twin_canvas.winfo_width() // 2,
                                    y=view.twin_canvas.winfo_height() // 2)
    view.root.update()
    frame_intact(view)


def test_the_current_scene_shows_on_its_card_and_the_screen_saver(view):
    shared_worker(view)
    view.lighting_tab = "scenes"
    view.open_page("lights")
    view.refresh_page()
    scenes = next(block for block in view.describe("lights") if block["is"] == "cards")["items"]
    assert [scene["text"] for scene in scenes if scene["current"]] == ["Fid"] and "Current" in page_words(view)
    view.show("saver")
    assert view.idle_lights.cget("text") == "Lights on · Fid"
    view.light_state = "failed"  # old readings are never shown as current
    view.refresh_page()
    assert view.idle_lights.cget("text") == ""
    view.worker = None
