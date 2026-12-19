"""Short display-only room guides. No command execution or hardware access."""

from help_reference import commands as reference_commands
import json
from pathlib import Path

GUIDE_SECTIONS = (("How to", "use"), ("Something wrong?", "help"), ("Room tour", "room"))

# Help topics are numbered steps. A step's action is a page or a fixed panel action,
# so the button next to it does exactly that step.
DEMO = (
    {
        "section": "use",
        "title": "Turn the lights on or off",
        "icon": "on",
        "caption": "Everyday lighting",
        "steps": [
            ["Go to Home.", "home"],
            ["Tap Lights on for everyday lighting, or Lights off.", None],
            ["The line under the buttons says when the lights confirmed it.", None],
        ],
    },
    {
        "section": "use",
        "title": "Change colour or brightness",
        "icon": "scenes",
        "caption": "White light, scenes, programmes",
        "steps": [
            ["Go to Lights.", "lights"],
            ["White light: drag warmth and brightness. The lights change when you let go.", None],
            ["Scenes: tap one. Fid is everyday light; Gradient spreads colour across the room.", None],
            ["Programmes such as Sun change the lights slowly until you press Stop.", None],
        ],
    },
    {
        "section": "use",
        "title": "Move the blinds",
        "icon": "blinds",
        "caption": "Lift, open or close",
        "steps": [
            ["Go to Home and use the blind buttons.", "home"],
            ["The panel cannot see the blinds. Look at them before pressing again.", None],
            ["No blind buttons? Blind movement is locked in Settings → Screen.", "screen"],
        ],
    },
    {
        "section": "use",
        "title": "Use your phone",
        "icon": "about",
        "caption": "The room website",
        "steps": [
            ["Join the room Wi-Fi. Its name and key are in Settings → About.", "about"],
            ["Scan the code there. The website controls the same lights.", None],
        ],
    },
    {
        "section": "help",
        "title": "Lights don't respond",
        "icon": "health",
        "caption": "Gentlest fix first",
        "steps": [
            ["Top right says Checking or Sending? Wait a few seconds.", None],
            ["Read the lights again. This changes nothing.", "check"],
            ["Restart the light software. Lights stay on, 30 seconds.", "restart-lights"],
            ["Restart all room software. About 2 minutes.", "restart-services"],
            ["A light still missing? Switch them off and on. Dark for 1 minute.", "power-cycle-lights"],
            ["Still stuck? Open Legacy, the original app, or ask at the CSCMS Suite (CII 7015).", "legacy"],
        ],
    },
    {
        "section": "help",
        "title": "Screen black or stuck",
        "icon": "screen",
        "caption": "Wake or restart this panel",
        "steps": [
            ["Black screen? It is resting. Touch and hold for 2 seconds.", None],
            ["Screen ignores touches? On a phone, open the room website and press Restart panel.", None],
            ["Here, the same button is in Settings → System.", "system"],
            ["Nothing works? Ask at the CSCMS Suite (CII 7015) to unplug the panel for 10 seconds.", None],
        ],
    },
    {
        "section": "help",
        "title": "Website not working",
        "icon": "link-off",
        "caption": "Phone and Wi-Fi",
        "steps": [
            ["Check your phone is on the room Wi-Fi.", "about"],
            ["Website says Offline? The panel may be restarting. Wait a minute and reload.", None],
            ["Still offline? Restart the panel in Settings → System.", "system"],
        ],
    },
    {
        "section": "room",
        "title": "The Smart Conference Room",
        "icon": "home",
        "caption": "A meeting room built for research",
        "text": "This is a working conference room and a research lab. It belongs to LESA, the Lighting Enabled Systems & Applications Center at Rensselaer, which studies lighting that can sense the people it serves.\n\n"
        "The Smart Conference Room brings lighting and several kinds of sensors into one shared space. Researchers compare their different views to study presence, movement and the room environment.\n\n"
        "Ceiling sensors measure distance or light colour. Four Azure Kinect cameras provide colour, depth and infrared reference views for comparing sensors.\n\n"
        "This tour starts no equipment or recording. A sensor appearing on the map does not mean it is currently connected or recording.",
        "links": [],
    },
    {
        "section": "room",
        "title": "Colour lighting",
        "visual": "channels",
        "actions": True,
        "icon": "on",
        "caption": "Ten lights, eight colours",
        "text": "Ten lights mix eight channels into white light and colour scenes. Gradient spreads colour across the room. Values are drive settings, not measured brightness.",
        "links": [],
    },
    {
        "section": "room",
        "title": "Sensing",
        "visual": "distance",
        "icon": "sensors",
        "caption": "Distance and colour from the ceiling",
        "text": "COMBO combines a coarse 8 × 8 distance grid with light-colour sensing. It times reflected light to estimate distance.\n\n"
        "IRMA Matrix gives a denser 25 × 20 distance view and reflected-signal strength. It measures distance, not body heat.\n\n"
        "Color sensors track light-colour changes without taking a photograph. Raw values need calibration for absolute measurements.",
        "links": [],
    },
    {
        "section": "room",
        "title": "Ceiling map",
        "icon": "sensors",
        "caption": "Where every sensor sits",
        "text": "Choose a sensor family to see where it sits on the ceiling.",
        "map": True,
        "links": [],
    },
)

# A small reference snapshot; Project-X remains the owner of geometry and capture.
CEILING_MAP = json.loads(Path(__file__).with_name("ceiling_map.json").read_text(encoding="utf-8"))

SUPPORT = (
    (
        "Lighting",
        "room",
        "Check connection reads current settings without changing the lights. If a change cannot be confirmed, the panel reads the lights again; press the control again if needed.",
        "",
    ),
    (
        "Power",
        "on",
        "Low supply voltage can slow the Pi and affect storage reliability. Check its supply, cable and connector; a separately powered LCD does not rule out a Pi power problem.\n\n"
        "Open the reference to distinguish current warnings from earlier ones. Do not hide warnings or repeatedly power-cycle. Shut down normally before changing power.",
        reference_commands("Power"),
    ),
    (
        "Ubuntu checks",
        "health",
        "Use a Terminal on the Ubuntu room computer. These commands inspect state; they do not start devices.\n\n"
        "ROS owns room controls. Status owns the TV display and its clients. Session presence alone does not prove health.",
        reference_commands("Ubuntu checks"),
    ),
    (
        "Start services",
        "health",
        "Room host only: stop experiments and check tmux sessions first. "
        "startROS.py replaces the ROS session; startStatus.py replaces Status. Do not use them as a quick connection fix.\n\n"
        "Installed paths below are instructions only, not automatic recovery.",
        reference_commands("Start services"),
    ),
    (
        "Restart computer",
        "off",
        "Room host only: stop recordings and coordinate with other room users. Restarting interrupts shared controls and feeds.\n\n"
        "Use the Ubuntu Restart action or its Terminal command below. After the desktop and network return, check ROS and Status; service autostart is not verified.",
        reference_commands("Restart computer"),
    ),
)


def connection(state, live=True):
    """Adapter state only; no claim of continuous or physical device health."""
    if not live:
        return "Preview", "link-off", "neutral"
    return {
        "ready": ("Ready", "link-ok", "good"),
        "applying": ("Sending", "clock", "waiting"),
        "connecting": ("Checking", "clock", "waiting"),
        "failed": ("Check needed", "link-off", "warning"),
    }.get(state, ("Offline", "link-off", "neutral"))
