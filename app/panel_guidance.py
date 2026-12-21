"""Room guide and read-only system/help presentation."""

from design_tokens import THEMES
from panel_common import alive
from time import monotonic
from panel_guides import DEMO, GUIDE_SECTIONS
from panel_guides import SUPPORT
from command_reference import command_tokens
from help_reference import reference
from room_actions import RESTARTS
from panel_common import GAP, ago, enabled, update
import sys
import tkinter as tk


class PanelGuidance:
    def system_contents(self):
        self.health_rendered = None
        if self.support_open:
            return self.support_topic_contents()

        def checked(header):
            box = tk.Frame(header, bg=self.bg)
            self.diagnostics_check = self.button(box, "Check now", self.check_room_diagnostics)
            self.diagnostics_check.pack(side="right")
            self.diagnostics_age = self.label(box, size="small", muted=True)
            self.diagnostics_age.pack(side="right", padx=2 * GAP)
            return box

        room = self.section(self.body, "Room health", checked)
        self.diagnostics_rows = tk.Frame(room, bg=self.bg)
        self.diagnostics_rows.pack(fill="x")
        self.diagnostics_empty = self.label(self.diagnostics_rows, "Not checked yet.", muted=True)
        self.diagnostics_entries, self.diagnostics_rows_key = [], None
        here, _, self.health_details = self.value_row(room, "This panel")
        self.health_details.config(fg=self.muted)
        self.power_label = self.label(here, muted=True)
        self.power_label.pack(side="right", padx=2 * GAP)
        self.system_blind_status_label = self.note(room)
        # Progress and problems sit in the header line, so the page never shifts.
        self.diagnostics_message = self.label(room.header, size="small", muted=True)
        self.diagnostics_message.pack(side="left", padx=2 * GAP)
        self.update_blind_buttons()

        def topics(header):
            names = [item[0] for item in SUPPORT]
            return self.selector(header, names, "Help topics", lambda name: self.choose_support(names.index(name)))

        self.recovery_contents(self.section(self.body, "Fix a problem", topics))

        self.poll_power()
        self.update_health()

    def support_topic_contents(self):
        """One help topic at a time, with an obvious way back to System."""
        self.button(self.body, "‹  Back to System", self.close_support).pack(anchor="w", pady=(0, 10))
        title, kind, text, commands = SUPPORT[self.support_page]
        self.label(self.body, title, 22).pack(anchor="w", pady=(0, 6))
        card = self.card(self.body, self.bg)
        card.pack(fill="x", pady=(6, 0))
        content = tk.Frame(card, bg=self.bg)
        content.pack(fill="x", padx=20, pady=14)
        show_commands = commands and self.support_commands_visible
        if not show_commands:
            for index, paragraph in enumerate(text.split("\n\n")):
                self.text(content, paragraph, 15, pady=(4 if index else 0, 0))
        else:
            guide = reference(title)
            steps = guide["steps"]
            self.support_step = max(0, min(self.support_step, len(steps) - 1))
            step = steps[self.support_step]
            context = self.label(content, guide["machine"] + " · " + guide["effect"], 14, True)
            if title in ("Start services", "Restart computer"):
                context.config(fg=self.warning)
            context.pack(anchor="w", pady=(4, 8))
            self.label(content, step["title"], 22).pack(anchor="w", pady=(0, 8))
            self.text(content, step["why"], 16, pady=(0, 12))
            self.command_block(content, step["commands"])
            self.label(content, "What to expect", 16).pack(anchor="w", pady=(12, 4))
            self.text(content, step["expect"], 15, True, pady=(0, 8))
            if len(steps) > 1:
                self.label(content, "Step %d of %d · use the same Terminal" % (self.support_step + 1, len(steps)),
                           14, True).pack(anchor="w")
            self.label(content, "Reference only · nothing is executed by this panel", 14, True
                       ).pack(anchor="w", pady=(4, 0))
            if len(steps) > 1:
                nav = self.row_buttons(content, [
                    ("Back to guidance", self.toggle_support_commands, False),
                    ("Previous step", lambda: self.change_support_step(-1), False),
                    ("Next step", lambda: self.change_support_step(1), False),
                ])
                nav[1].config(state=enabled(self.support_step))
                nav[2].config(state=enabled(self.support_step < len(steps) - 1))
        if commands and (not show_commands or len(steps) == 1):
            self.row_buttons(content, [("Back to guidance" if show_commands else "View command steps",
                                        self.toggle_support_commands, False)], height=60)

    def command_block(self, parent, commands):
        """Terminal commands, coloured like the website's, read only."""
        mono = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
        code = tk.Text(parent, font=(mono, 13), height=len(commands.splitlines()), width=1, bg=self.control,
                       fg=self.ink, bd=0, highlightthickness=0, padx=16, pady=12, wrap="none",
                       takefocus=False, cursor="arrow")
        for kind, colour, style in (
            ("command", self.ink, "bold"), ("option", self.muted, "normal"), ("path", self.accent, "normal"),
            ("string", self.accent, "normal"), ("number", self.muted, "normal"),
            ("comment", self.muted, "italic"), ("operator", self.ink, "bold"),
        ):
            code.tag_configure(kind, foreground=colour, font=(mono, 13, style))
        for token in command_tokens(commands):
            code.insert("end", token["text"], token["kind"])
        code.config(state="disabled")
        code.pack(fill="x")

    def check_room_diagnostics(self):
        self.refresh_status()
        self.update_recovery_view()
        self.update_room_diagnostics()

    def update_room_diagnostics(self):
        data = self.room_diagnostics()
        detail = "Checking now." if data["checking"] else "" if data["state"] != "unavailable" else data["detail"]
        actions = self.room_actions
        if actions.running in RESTARTS:
            detail = "Restarting: " + (actions.progress or "working on the room computer.")
        elif actions.result and actions.result.get("verb") in RESTARTS:
            detail = "Last restart: " + actions.result.get("detail", actions.result.get("result", ""))
        age = data["age_s"]
        # Short enough to sit beside "Room health" and Check now without clipping.
        observed = "Not checked yet" if age is None else "Checked " + ago(age)
        for label, text in ((self.diagnostics_message, detail), (self.diagnostics_age, observed)):
            update(label, text=text)
        update(self.diagnostics_message, fg=self.warning if data["state"] == "unavailable" else self.ink)
        update(self.diagnostics_check, state=enabled(data["can_check"]),
               text="Checking…" if data["checking"] else "Check now")
        entries = tuple((item["name"], item["state"], item.get("text")) for item in data["services"])
        if entries == self.diagnostics_rows_key:
            return
        self.diagnostics_rows_key = entries
        if entries:
            self.diagnostics_empty.pack_forget()
        else:
            self.diagnostics_empty.pack(anchor="w", pady=6)
        for index, (name, status, text) in enumerate(entries):
            if index == len(self.diagnostics_entries):
                self.diagnostics_entries.append(self.value_row(self.diagnostics_rows, size=16))
            row, heading, result = self.diagnostics_entries[index]
            row.pack(fill="x")
            heading.config(text=name)
            result.config(
                text=text or ("Listed" if status == "listed" else "Missing"),
                fg=self.good if status == "listed" else self.warning,
            )
        for row, _, _ in self.diagnostics_entries[len(entries):]:
            row.pack_forget()

    FAMILIES = {"help": ("use", "help"), "tour": ("room",)}

    def open_guide(self, family="help"):
        if self.mode == "guide" and self.guide_family == family:
            self.choose_guide(-1)
        else:
            if self.guide_family != family:  # each family remembers nothing of the other
                self.guide_family, self.guide_page = family, -1
            self.show("guide")

    def open_tour(self):
        self.open_guide("tour")

    def choose_guide(self, index):
        self.guide_page = index
        if index >= 0:
            self.guide_section = DEMO[index]["section"]
            self.guide_family = "tour" if self.guide_section == "room" else "help"
        self.show("guide")

    def step_action(self, name):
        """The button beside a help step: a page, or the same fixed action System offers."""
        pages = {"home": ("Go to Home", self.open_home), "lights": ("Go to Lights", self.open_lighting),
                 "system": ("Open System", lambda: self.open_advanced("system")),
                 "screen": ("Open Screen", lambda: self.open_advanced("screen")),
                 "about": ("Open About", lambda: self.open_advanced("about")),
                 "check": ("Check connection", self.check_connection_after_release),
                 "restart-lights": ("Restart lights", self.restart_lights_pressed),
                 "restart-services": ("Restart services", lambda: self.restart_lights_pressed("restart-services")),
                 "power-cycle-lights": ("Power-cycle", lambda: self.restart_lights_pressed("power-cycle-lights")),
                 "legacy": ("Open Legacy", lambda: self.show("original"))}
        return pages[name]

    def guide_view(self):
        sections = [(title, key) for title, key in GUIDE_SECTIONS if key in self.FAMILIES[self.guide_family]]
        if self.guide_family == "tour":
            return self.tour_view()
        if self.guide_page < 0:
            hub = tk.Frame(self.body, bg=self.bg)
            hub.pack(fill="x")
            for column, (title, section) in enumerate(sections):
                hub.columnconfigure(column, weight=1, uniform="guide")
                group = tk.Frame(hub, bg=self.bg)
                group.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else 3 * GAP, 0))
                group = self.section(group, title)
                for index, topic in enumerate(DEMO):
                    if topic["section"] == section:
                        self.link_button(group, topic["title"], topic["icon"],
                                         lambda index=index: self.choose_guide(index)).pack(fill="x", pady=(0, GAP))
            return
        indices = [i for i, topic in enumerate(DEMO) if topic["section"] == self.guide_section]
        topic = DEMO[self.guide_page]
        position = indices.index(self.guide_page)
        section = dict((key, label) for label, key in GUIDE_SECTIONS)[self.guide_section]
        heading = tk.Frame(self.body, bg=self.bg)
        heading.pack(fill="x", pady=(0, 2 * GAP))
        tk.Label(heading, image=self.icon(topic["icon"], self.icon_colour), bg=self.bg).pack(
            side="left", padx=(0, 2 * GAP))
        self.label(heading, topic["title"], "title").pack(side="left")
        self.label(heading, "%s · %d of %d" % (section, position + 1, len(indices)), "small", True).pack(side="right")
        if topic.get("steps"):
            # One card per step: number, what to do, and a button that does it.
            for number, (text, action) in enumerate(topic["steps"], 1):
                card = self.card(self.body)
                card.pack(fill="x", pady=(0, GAP))
                badge = self.label(card, str(number), "heading")
                badge.config(width=2)
                badge.pack(side="left", padx=(2 * GAP, GAP), pady=GAP)
                if action:
                    text_, command = self.step_action(action)
                    button = self.button(card, text_, command)
                    button.config(width=16)
                    button.pack(side="right", padx=GAP, pady=GAP)
                    if action == "legacy":
                        self.legacy_button = button
                self.text(card, text, side="left", expand=True, pady=GAP + 4)
            self.guide_footer(indices, position)
            return
        self.guide_footer(indices, position)

    def tour_view(self):
        """One page: the live room on top, chips to explore it, one short story."""
        stops = [i for i, topic in enumerate(DEMO) if topic["section"] == "room"]
        if self.guide_page not in stops:
            self.guide_page, self.guide_section = stops[0], "room"
        topic = DEMO[self.guide_page]
        self.twin_view(self.body, topic["twin"], 404)  # same on every stop: nothing moves
        chips = self.row_buttons(self.body, [(DEMO[i]["chip"], lambda i=i: self.choose_guide(i), i == self.guide_page)
                                             for i in stops])
        chips[0].master.pack_configure(pady=(GAP, 2 * GAP))
        self.label(self.body, topic["title"], "heading").pack(anchor="w")
        self.text(self.body, topic["text"], muted=True, pady=(GAP // 2, GAP))
        if topic.get("actions"):
            actions = self.row_buttons(
                self.body,
                [("Lights on (Fid)", self.lights_on, False),
                 ("Show Gradient", lambda: self.apply("gradient", immediate=True), False),
                 ("Go to Lights  ›", lambda: self.open_advanced("lighting"), False)],
            )
            actions[1]._gradient = True
            self.light_buttons.extend(actions[:2])  # disabled whenever the lights are not safe to use
            self.update_light_buttons()

    def guide_footer(self, indices, position):
        items = [("Previous", lambda: self.change_guide(-1), False), ("Next", lambda: self.change_guide(1), False)]
        if self.guide_family == "help":
            items.insert(0, ("All help topics", lambda: self.choose_guide(-1), False))
        buttons = self.row_buttons(self.footer, items)
        self.footer_status.pack_forget()
        self.guide_footer_navigation = buttons[0].master
        self.guide_footer_navigation.pack_configure(pady=GAP)
        previous, following = buttons[-2:]
        previous.config(state=enabled(position))
        following.config(state=enabled(position < len(indices) - 1))
        for button, kind in zip(buttons, ["chevron-left"] * (len(buttons) - 1) + ["chevron-right"]):
            colour = self.muted if button.cget("state") == "disabled" else self.ink
            button.config(image=self.icon(kind, colour, 24), compound="left")

    def change_guide(self, delta):
        indices = [i for i, topic in enumerate(DEMO) if topic["section"] == self.guide_section]
        position = max(0, min(len(indices) - 1, indices.index(self.guide_page) + delta))
        self.guide_page = indices[position]
        self.render()

    def choose_support(self, index):
        self.support_page = index
        self.support_step = 0
        self.support_commands_visible = False
        self.support_open = True
        self.render()

    def close_support(self):
        self.support_open = self.support_commands_visible = False
        self.support_step = 0
        self.render()

    def toggle_support_commands(self):
        self.support_commands_visible = not self.support_commands_visible
        self.render()

    def change_support_step(self, delta):
        steps = reference(SUPPORT[self.support_page][0])["steps"]
        self.support_step = max(0, min(len(steps) - 1, self.support_step + delta))
        self.render()

    def open_lighting_help(self):
        if self.handoff_busy():
            return
        changed = (self.support_open
                   or self.support_commands_visible or self.support_page != 0 or self.support_step != 0)
        self.support_page = 0
        self.support_step = 0
        self.support_commands_visible = self.support_open = False
        if self.mode == "health" and self.advanced_page == "system" and changed:
            self.render()
        else:
            self.open_advanced("system")

    def refresh_resources(self):
        answer = self.resources.take()
        if answer:
            self.health_cache = answer[0] or {"error": answer[1]}
        if monotonic() - self.health_at >= 5:
            self.health_at = monotonic()
            self.resources.start()

    def update_health(self):
        if self.mode != "health":
            return
        self.refresh_resources()
        if self.support_open:
            return
        if alive(self.diagnostics_rows):
            self.update_room_diagnostics()
        h = self.health_cache
        key = (tuple(sorted(h.items())), self.theme)
        if key == self.health_rendered:
            return
        self.health_rendered = key
        if not h or "error" in h:
            self.power_label.config(
                text="", fg=self.muted,
            )
        if not h:
            self.health_details.config(text="Checking panel resources…")
            return
        if "error" in h:
            self.health_details.config(
                text="Reading unavailable"
            )
            return
        self.health_details.config(
            text="%d MB memory free · %.0f GB disk free · %.0f °C"
            % (h["ram_available"], h["disk_available"], h["temperature"])
        )
        # Only a problem is worth a word here.
        self.power_label.config(
            text="Low power supply" if h.get("power_warning") else "",
            fg=THEMES[self.theme]["warning"],
        )

    def room_diagnostics(self):
        """Room health as both front ends show it: the room computer's own report."""
        actions = self.room_actions
        checking = actions.running == "status"
        observed, observed_at = actions.status_observation or (None, None)
        state = ("unconfigured" if not actions.configured
                 else "available" if actions.reachable is not False else "unavailable")
        return {
            "state": state,
            "services": actions.rows(),
            "observed_at": observed_at,
            "age_s": None if observed is None else max(0, monotonic() - observed),
            "checking": checking,
            "can_check": bool(actions.configured and actions.running is None
                              and not self.closed and not self.closing and not self.power_busy()),
            "detail": {"unconfigured": "Room health checks are not set up on this panel.",
                       "unavailable": "The room computer did not answer."}.get(state, ""),
        }

    def refresh_status(self):
        return self.room_diagnostics()["can_check"] and self.room_actions.start("status")
