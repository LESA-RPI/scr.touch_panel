"""Room signage: white cards on light grey. One LESA blue marks what is on or chosen and the main action
of a dialog; where you are is neutral. Green and amber only for status."""

THEMES = {
    "light": {
        "bg": "#f0f2f4",
        "surface": "#ffffff",
        "ink": "#24292d",
        "muted": "#566067",
        "control": "#d9e0e4",
        "border": "#dce1e4",
        "accent": "#1f5f99",
        "selected_ink": "#ffffff",
        "accent_pressed": "#2a72b3",
        "pressed": "#c6cfd4",
        "icon_colour": "#515d65",
        "good": "#1d6f44",
        "warning": "#875709",
        "weather_warm": "#a16a24",
        "weather_cool": "#3b7590",
    },
    "dark": {
        "bg": "#141516",
        "surface": "#202224",
        "ink": "#f2f2f2",
        "muted": "#bdbdbd",
        "control": "#34373a",
        "border": "#3a3d40",
        "accent": "#2e6eaa",
        "selected_ink": "#ffffff",
        "accent_pressed": "#255d94",
        "pressed": "#46494d",
        "icon_colour": "#c7cbce",
        "good": "#89caa2",
        "warning": "#e8b86a",
        "weather_warm": "#e5b874",
        "weather_cool": "#8cb8db",
    },
}

# One text scale for the touch panel and the website: the same six names, sized for each.
# Panel values are font points (1280 x 800, read from a step away); web values are pixels.
TEXT = {
    "panel": {"display": 150, "figure": 54, "title": 25, "heading": 20, "body": 17, "small": 14},
    "web": {"display": 84, "figure": 44, "title": 30, "heading": 19, "body": 16, "small": 14},
}
WEB = {"tap": 48, "space": 20,  # touch height, and the gap between groups
       "card_corner": 14, "button_corner": 10}  # round only here: on the panel every corner would be drawn by hand
# What differs on a phone and on a large screen; app.css has the layouts at the same two widths.
SCREENS = (("(max-width:760px)", {"title": 24, "heading": 18, "space": 16}),
           ("(min-width:1600px)", {"title": 34, "heading": 22, "body": 18, "small": 16}))


def css():
    """Generated browser/tokens.css: colour roles per theme plus the web scale."""
    def block(selector, values):
        lines = "".join("  --%s:%s;\n" % (name.replace("_", "-"), value) for name, value in values.items())
        return "%s{\n%s}\n" % (selector, lines)

    def pixels(sizes):
        return {name: "%dpx" % value for name, value in sizes.items()}

    return (
        "/* Generated from app/design_tokens.py by app/export_room_content.py. Do not edit. */\n"
        + block(":root", dict(THEMES["light"], **pixels(dict(TEXT["web"], **WEB))))
        + block("[data-theme=dark]", THEMES["dark"])
        # Follow the device before any script runs, so dark phones never flash light.
        + "@media (prefers-color-scheme: dark){\n"
        + block(":root:not([data-theme=light])", THEMES["dark"])
        + "}\n"
        + "".join("@media %s{\n%s}\n" % (width, block(":root", pixels(sizes))) for width, sizes in SCREENS)
    )


WEATHER_ACCENTS = {
    name: "weather_warm" for name in ("sun", "moon", "cloud-sun", "cloud-moon")
}
WEATHER_ACCENTS.update(
    {name: "weather_cool" for name in ("cloud-rain", "cloud-snow", "cloud-lightning")}
)
