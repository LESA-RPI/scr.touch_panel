# SCR room touch panel

Use the Beta touch panel or room website to control the LESA Smart Conference Room.

| Page | What you can do |
|---|---|
| Home | Turn the lights on or off, open, close or lift the blinds, and see the time and outdoor weather. Lights on applies Fid. Home also shows the room's temperature and CO₂. **Dimmer** and **Brighter** change the level and keep the colour; the number between them is the level now. **Undo** reverses the last light change. |
| Lights | Adjust white light, choose a scene, run a programme when available, or mix the light colours. |
| Help | Numbered steps for everyday tasks and for when something goes wrong, gentlest fix first. |
| Tour | A live 3D picture of the room: the lights as they are now, and what each kind of sensor sees. Touch the floor to try a seat. Positions are approximate. |
| Settings | Open Screen, Appearance, Date & weather, System or About. About shows the version and build. |

Join **SCR_AP** and use the website QR in **Settings → About** on the panel.
Ask at the CSCMS Suite (CII 7015) for the Wi-Fi key. [LESA room guide](https://app.notion.com/p/f8f36eb121b04faeac3259d5ce380308)

Use the blind buttons on **Home** when the blinds are connected. The controls report
whether the room accepted a request. **Settings → Preferences** can lock or hide them.

## Check the room or switch to Legacy

- **Ready** means lighting controls are available. If you see **Check needed**,
  press it and choose **Check connection**.
  The check keeps the current light levels. Wait for Ready before making another change.
- **Help → Lights don't respond** has one button, **Fix the lights**: it reads the lights and restarts only what is needed.
  Below it are the single steps, the quickest first: Check connection, Restart lights,
  Restart room software, Reset light power. Each restart asks first and says what happens. A grey button says why
  when pressed. **Settings → System** restarts the touch panel itself.
  Restart lights keeps the lights on unless one is off the network; then the room is dark for
  about a minute. Wait for the follow-up check; after an error, choose **Check connection**.
- **Settings → Power** shows the room's power use for the last day and week, and turns the TOF sensor and
  HVAC outlets off or on (at the touch panel, after a confirmation).
- If a light or the room software stays down for 15 minutes, **Home** says what and since when.
- After a power cut the panel starts the room software again by itself, once the room computer is back. If the panel
  itself stops, it starts again within a minute or two and only reads the lights.
- The room software restarts itself weekly in the early morning when nobody is using the panel. Pause this
  in Settings → Power.
- **Legacy** opens the original app from **Settings → System**, or as the last step in Help.
  Website lighting pauses while Legacy is open. Choose **Home** to return to Beta.
  The panel stops Sun/Circ and checks the lights before returning to Ready.
- **Website offline** means the site cannot reach the panel. It reconnects automatically.

## For maintainers and agents

- [AGENTS.md](AGENTS.md) for ownership, safety and contribution rules.
- [WORKFLOWS.md](WORKFLOWS.md) for deployment, setup and recovery.
- [docs/interface.md](docs/interface.md) for command and data contracts.

Touch interface by **Diyanko Bhowmik**, with Codex assistance. Original contributors are in Git history.
The supplied LESA logo is retained unchanged. Control and weather artwork is adapted from
[Lucide](https://lucide.dev/), with notices and [licence](assets/icons/LICENSE).
