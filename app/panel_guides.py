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
        "title": "A room that senses itself",
        "chip": "Overview",
        "icon": "home",
        "caption": "One room, one living picture",
        "twin": None,
        "text": "A working meeting room at LESA, the Lighting Enabled Systems & Applications Center at Rensselaer. "
        "Its lights, sensors and cameras come together in one living picture of the room.",
    },
    {
        "section": "room",
        "title": "Light you can tune",
        "chip": "Lights",
        "icon": "on",
        "caption": "Ten lights, eight colour channels",
        "twin": "lights",
        "actions": True,
        "text": "Ten ceiling lights mix eight colours into any white or colour, shown here as they are now.",
    },
    {
        "section": "room",
        "title": "Combo sensors",
        "chip": "Combo",
        "icon": "sensors",
        "caption": "Distance and colour from the ceiling",
        "twin": "combo",
        "text": "Forty small boards in the ceiling time pulses of invisible light to measure distance across an 8 × 8 grid, "
        "and read the light's colour. Their views overlap, so each seat is seen several times. Shapes, never faces.",
    },
    {
        "section": "room",
        "title": "IRMA depth sensors",
        "chip": "IRMA",
        "icon": "sensors",
        "caption": "A sharper depth view",
        "twin": "irma",
        "text": "Eighteen IRMA depth sensors give a finer, wider view of where people sit and stand. "
        "Together with the combo boards they let researchers compare cheap and better sensors in the same room.",
    },
    {
        "section": "room",
        "title": "The colour of light",
        "chip": "Colour",
        "icon": "scenes",
        "caption": "One colour sensor per ceiling tile",
        "twin": "colour",
        "text": "A colour sensor above almost every ceiling tile follows the room's light through the day. "
        "Since 2015 they have shown how daylight and the lights mix, and helped cut lighting energy by about half."
    },
    {
        "section": "room",
        "title": "Kinect cameras as teachers",
        "chip": "Kinect",
        "icon": "screen",
        "caption": "Depth cameras in the corners",
        "twin": "kinects",
        "text": "Four Azure Kinect depth cameras high in the corners see the room from different angles. "
        "They track people precisely, as teachers for the simpler ceiling sensors."
    },
    {
        "section": "room",
        "title": "Air and comfort",
        "chip": "Air",
        "icon": "health",
        "caption": "CO₂, temperature, humidity",
        "twin": "air",
        "text": "Six wall monitors, beside the whiteboard, either side of the back window and on each long wall, "
        "read CO₂, temperature and humidity, while vents in the ceiling bring in fresh air. "
        "Motion sensors, door sensors and the power supply complete the picture."
    },
    {
        "section": "room",
        "title": "The big question",
        "chip": "Why",
        "icon": "about",
        "caption": "What the room is for",
        "twin": None,
        "text": "Can small, low-cost sensors in the ceiling understand how a room is used, and light it better, "
        "while respecting the people in it? Everything here helps answer that.",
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
