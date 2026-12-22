"""Short display-only room guides. No command execution or hardware access."""

from help_reference import commands as reference_commands

# (what, how, the page its button opens)
EVERYDAY = (
    ("Lights", "On, Off, Brightness and Warmth are on Home. The words beside Lights there say when the room "
     "confirmed the change.", "home"),
    ("Scenes and colours", "Ready-made scenes, programmes that change the light by themselves, and a slider for each colour "
     "are on Lights.", "lights"),
    ("Blinds", "The buttons are on Home. The panel cannot see the blinds, so look at them before pressing again. "
     "Buttons grey or missing? Look in Preferences.", "preferences"),
    ("About this room", "What the sensors and cameras in the ceiling are for.", "tour"),
)

LIGHTS_HELP = "help/Lights don't respond"  # the words at the top right open this when the lights need someone

# When something is wrong: numbered steps. A step's action is a page or a fixed panel action,
# so the button next to it does exactly that step.
HELP = (
    {
        "title": LIGHTS_HELP.split("/")[1],
        "lights": True,  # what the lights are doing now, above the steps
        "steps": [
            ["Top right says Checking or Sending? Wait a few seconds.", None],
            ["Check connection reads the lights again. Light levels stay.", "check"],
            ["Restart the light software, 30 seconds. If a light is out, the room is dark for 1 minute.", "restart-lights"],
            ["Restart all the room software: lights, blinds and sensors. 2 minutes.", "restart-services"],
            ["A light still missing? Cut the power to all lights and give it back. Dark for 1 minute.", "power-cycle-lights"],
            ["Still stuck? Open Legacy, the original app, or ask at the CSCMS Suite (CII 7015).", "legacy"],
        ],
    },
    {
        "title": "Screen black or stuck",
        "steps": [
            ["Black screen? It is resting. Touch and hold for 2 seconds.", None],
            ["Screen frozen? It starts again by itself within 2 minutes.", None],
            ["Still ignores touches? On the room website, press Restart panel in Settings → System.", "system"],
            ["Nothing works? Ask at the CSCMS Suite (CII 7015) to unplug the panel for 10 seconds.", None],
        ],
    },
    {
        "title": "Website not working",
        "steps": [
            ["Check your phone is on the room Wi-Fi.", "phone"],
            ["Website says Panel offline? It may be restarting. The page comes back by itself, wait 2 minutes.", None],
            ["Still offline? Restart the panel in Settings → System.", "system"],
        ],
    },
)

# The stops of the room tour.
TOUR = (
    {
        "title": "A room that senses itself",
        "chip": "Overview",
        "twin": None,
        "text": "A working meeting room at LESA, the Lighting Enabled Systems & Applications Center at Rensselaer. "
        "Its lights, sensors and cameras come together in one living picture of the room.",
    },
    {
        "title": "Light you can tune",
        "chip": "Lights",
        "twin": "lights",
        "actions": True,
        "text": "Ten ceiling lights mix eight colours into any white or colour, shown here as they are now.",
    },
    {
        "title": "Combo sensors",
        "chip": "Combo",
        "twin": "combo",
        "text": "Forty small boards in the ceiling time pulses of invisible light to measure distance, "
        "and read the light's colour. Their views overlap, so each seat is seen several times. Shapes, never faces.",
    },
    {
        "title": "IRMA depth sensors",
        "chip": "IRMA",
        "twin": "irma",
        "text": "Eighteen IRMA depth sensors give a finer, wider view of where people sit and stand. "
        "Together with the combo boards they let researchers compare cheap and better sensors in the same room.",
    },
    {
        "title": "The colour of light",
        "chip": "Colour",
        "twin": "colour",
        "text": "A colour sensor above almost every ceiling tile follows the room's light through the day. "
        "Since 2015 they have shown how daylight and the lights mix, and helped cut lighting energy by about half."
    },
    {
        "title": "Kinect cameras as teachers",
        "chip": "Kinect",
        "twin": "kinects",
        "text": "Four Azure Kinect depth cameras high in the corners see the room from different angles. "
        "They track people precisely, as teachers for the simpler ceiling sensors."
    },
    {
        "title": "Air and comfort",
        "chip": "Air",
        "twin": "air",
        "text": "Six wall monitors read CO₂, temperature and humidity, and vents in the ceiling bring in fresh air. "
                "Motion sensors, door sensors and the power supply complete the picture.",
    },
    {
        "title": "The big question",
        "chip": "Why",
        "twin": None,
        "text": "Can small, low-cost sensors in the ceiling understand how a room is used, and light it better, "
        "while respecting the people in it? Everything here helps answer that.",
    },
)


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
