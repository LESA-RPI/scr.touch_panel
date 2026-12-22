# Contributors and agents

SCR is a small room project used mostly by students, researchers and visitors.
Keep it simple: small readable changes, no new layers or process unless they
remove more than they add.

- **Where things live:** README.md (room users), WORKFLOWS.md (setup and
  operation), docs/interface.md (contracts). Don't create parallel docs.
- **Consistency:** the panel and website are two front ends of one system: shared data, behaviour,
  wording and the version
  in app/panel_version.py. Headers say Beta; Git/build details appear only in About.
  Legacy (the original app) stays intact as the fallback.
- **Design:** no coloured active edges, selection rails or decorative highlight
  strips. Use clear typography, spacing and explicit state text. Prefer one
  current-value selector for saved preferences to rows of toggle-like tiles.
  Keep navigation obvious for newcomers and direct actions distinct from page links;
  adapt the layout to touch panel, phone and desktop instead of copying it.
- **Pages:** `app/panel_pages.py` says once, as plain data, what a page shows and offers; `app/panel_painter.py` and
  `browser/js/painter.js` draw it. To add, move or remove something, change the description only.
  Every page works this way; pages with parts have tabs (`TABS`). The website asks the panel for one page at a time.
- **Building blocks:** both painters use `app/panel_widgets.py` and `browser/js/blocks.js`. Text sizes go
  by name (`app/design_tokens.py`, the same six on both). Fix a look or a cut-off text in the block, not on the page.
  The checks find pages by themselves and fail on cut-off text; `tests/room.py HOST --fit` does so on the real screen.
- **Room safety:** one controller owns each piece of hardware. Restart room
  services only through the fixed actions in `room/room_action.py` (the panel's
  Restart lights, Restart room services, Power-cycle lights and the weekly
  restart) or with the researcher's yes; never install packages on room
  machines to make something work.
  Uncertain light results block changes and retries until checked. Before a live
  action, check the deployed version and the current process.
- **Ownership:** general panel code belongs here; Project-X owns its recorder
  integration and the room geometry behind the tour (`app/room_twin.json` is a snapshot).
- **Git:** work on a branch with a draft PR; the researcher approves merges to
  main. No force-push or history rewrites.
- **Checks:** `python check.py` (CI runs the same on every push, with pictures of each page).
  Try changes in the pretend room, `python app/fake_room.py`, first. `python tests/room.py` then checks the real
  panel, only when the room is empty and the researcher agreed. For UI changes,
  look at the panel at 1280×800 and the website on phone and desktop, light and dark.
- **Writing:** PRs and commits lead with what changes for room users. Keep
  evidence short and below. No credentials, host details or participant information.
- Keep the short private handoff (.local/README.md) current after deployments.
