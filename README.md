# SCR room touch panel

Use the Beta touch panel or room website to control the LESA Smart Conference Room.

| Page | What you can do |
|---|---|
| Home | Turn the lights on or off, use the blinds when unlocked, and see the time and outdoor weather. Lights on applies Fid. |
| Lights | Adjust white light, choose a scene, run a programme when available, or mix the light colours. |
| Guide | Take the room tour, explore the ceiling map, and find help with the controls. The map shows reference positions. |
| Settings | Open Screen, Appearance, Date & weather, System or About. About shows the version and build. |

Join **SCR_AP** and use the website QR in **Guide** or **Settings → About** on the panel.
Ask the room host for the Wi-Fi key. [LESA room guide](https://app.notion.com/p/f8f36eb121b04faeac3259d5ce380308)

Blinds start **Locked**. In **Settings → Screen**, show the blind buttons and
unlock them when the blinds are connected. Use the buttons on **Home** to move
them. The controls report whether the room accepted a request.

## Check the room or switch to Legacy

- **Ready** means lighting controls are available. If you see **Check needed**,
  open the header status or **Settings → System** and choose **Check connection**.
  The check keeps the current light levels. Wait for Ready before making another change.
- If a light is missing or the check fails, use **Restart lights** on the touch
  panel under **Settings → System** and confirm. If a light is off the network,
  the ceiling lights may go dark for about a minute. Wait for the follow-up
  check. If the restart reports an error, choose **Check connection** before continuing.
- **Legacy** opens the original app from the panel rail or **Settings → System → Open Legacy app**.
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
