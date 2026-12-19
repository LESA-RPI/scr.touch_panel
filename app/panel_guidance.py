"""Room guide and read-only system/help presentation."""

from panel_guides import DEMO, GUIDE_SECTIONS
from panel_guides import SUPPORT
from panel_guides import CEILING_MAP
from panel_common import CHANNELS, CHANNEL_COLOURS
from command_reference import command_tokens
from help_reference import reference
from room_actions import RESTARTS
from panel_common import GAP, TEXT
import sys
import tkinter as tk


class PanelGuidance:
    def system_contents(self):
        self.health_rendered = None
        if getattr(self, "support_open", False):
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
        here = tk.Frame(room, bg=self.bg)
        here.pack(fill="x")
        self.label(here, "This panel").pack(side="left")
        self.health_details = self.label(here, muted=True)
        self.health_details.pack(side="right")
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
        self.power_buttons = []
        back = self.button(self.body, "‹  Back to System", self.close_support)
        back.config(font=(self.font_family, 17), pady=10)
        back.pack(anchor="w", pady=(0, 10))
        title, kind, text, commands = SUPPORT[self.support_page]
        self.label(self.body, title, 22).pack(anchor="w", pady=(0, 6))
        card = tk.Frame(
            self.body, bg=self.bg, highlightbackground=self.border, highlightthickness=1
        )
        card.pack(fill="x", pady=(6, 0))
        content = tk.Frame(card, bg=self.bg)
        content.pack(fill="x", padx=20, pady=14)
        show_commands = commands and self.support_commands_visible
        if not show_commands:
            for index, paragraph in enumerate(text.split("\n\n")):
                self.wrap_label(self.label(content, paragraph, 15)).pack(
                    fill="x", pady=(4 if index else 0, 0)
                )
        else:
            guide = reference(title)
            steps = guide["steps"]
            self.support_step = max(0, min(self.support_step, len(steps) - 1))
            step = steps[self.support_step]
            commands = step["commands"]
            context = self.label(
                content, guide["machine"] + " · " + guide["effect"], 14, True
            )
            if title in ("Start services", "Restart computer"):
                context.config(fg=self.warning)
            context.pack(anchor="w", pady=(4, 8))
            self.label(content, step["title"], 22).pack(anchor="w", pady=(0, 8))
            self.wrap_label(self.label(content, step["why"], 16)).pack(
                fill="x", pady=(0, 12)
            )
            mono = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
            code = tk.Text(
                content,
                font=(mono, 13),
                height=len(commands.splitlines()),
                width=1,
                bg=self.control,
                fg=self.ink,
                bd=0,
                highlightthickness=0,
                padx=16,
                pady=12,
                wrap="none",
                takefocus=False,
                cursor="arrow",
            )
            for kind, colour, style in (
                ("command", self.ink, "bold"),
                ("option", self.muted, "normal"),
                ("path", self.accent, "normal"),
                ("string", self.accent, "normal"),
                ("number", self.muted, "normal"),
                ("comment", self.muted, "italic"),
                ("operator", self.ink, "bold"),
            ):
                code.tag_configure(kind, foreground=colour, font=(mono, 13, style))
            for token in command_tokens(commands):
                code.insert("end", token["text"], token["kind"])
            code.config(state="disabled")
            code.pack(fill="x")
            self.label(content, "What to expect", 16).pack(anchor="w", pady=(12, 4))
            self.wrap_label(self.label(content, step["expect"], 15, True)).pack(
                fill="x", pady=(0, 8)
            )
            if len(steps) > 1:
                self.label(
                    content,
                    "Step %d of %d · use the same Terminal"
                    % (self.support_step + 1, len(steps)),
                    14,
                    True,
                ).pack(anchor="w")
            self.label(
                content, "Reference only · nothing is executed by this panel", 14, True
            ).pack(anchor="w", pady=(4, 0))
            if len(steps) > 1:
                nav = self.row_buttons(
                    content,
                    [
                        ("Back to guidance", self.toggle_support_commands, False),
                        ("Previous step", lambda: self.change_support_step(-1), False),
                        ("Next step", lambda: self.change_support_step(1), False),
                    ],
                )
                nav[1].config(state="normal" if self.support_step else "disabled")
                nav[2].config(
                    state="normal" if self.support_step < len(steps) - 1 else "disabled"
                )
        if commands and (not show_commands or len(steps) == 1):
            self.row_buttons(
                content,
                [
                    (
                        "Back to guidance" if show_commands else "View command steps",
                        self.toggle_support_commands,
                        False,
                    )
                ],
                height=60,
            )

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
        observed = ("Not checked yet" if age is None else "%d s ago" % max(0, int(age)) if age < 60
                    else "%d min ago" % int(age // 60) if age < 3600 else "%d h ago" % int(age // 3600))
        for label, text in ((self.diagnostics_message, detail), (self.diagnostics_age, observed)):
            if label.cget("text") != text:
                label.config(text=text)
        colour = self.warning if data["state"] == "unavailable" else self.ink
        if self.diagnostics_message.cget("fg") != colour:
            self.diagnostics_message.config(fg=colour)
        check = self.diagnostics_check
        state, text = ("normal" if data["can_check"] else "disabled"), ("Checking…" if data["checking"] else "Check now")
        if check.cget("state") != state or check.cget("text") != text:
            check.config(state=state, text=text)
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
                row = tk.Frame(self.diagnostics_rows, bg=self.bg)
                heading = self.label(row, size=16)
                heading.pack(side="left")
                result = self.label(row, size=16)
                result.pack(side="right")
                self.diagnostics_entries.append((row, heading, result))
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
        if self.guide_page < 0 and self.guide_family == "tour":
            # Story cards fill the page: big icon, title, one line.
            grid = tk.Frame(self.body, bg=self.bg)
            grid.pack(fill="both", expand=True, pady=(0, 2 * GAP))
            stories = [i for i, topic in enumerate(DEMO) if topic["section"] == "room"]
            for n, index in enumerate(stories):
                topic = DEMO[index]
                grid.columnconfigure(n % 2, weight=1, uniform="tour")
                grid.rowconfigure(n // 2, weight=1, uniform="tour")
                card = self.button(grid, "%s\n%s" % (topic["title"], topic["caption"]),
                                   lambda index=index: self.choose_guide(index))
                card.config(image=self.icon(topic["icon"], self.ink, 56), compound="top",
                            font=(self.font_family, TEXT["heading"]), justify="center", pady=3 * GAP)
                card.grid(row=n // 2, column=n % 2, sticky="nsew",
                          padx=(0 if n % 2 == 0 else GAP, GAP if n % 2 == 0 else 0),
                          pady=(0 if n < 2 else GAP, GAP if n < 2 else 0))
            return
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
                card = tk.Frame(self.body, bg=self.surface, highlightthickness=1, highlightbackground=self.border)
                card.pack(fill="x", pady=(0, GAP))
                badge = self.label(card, str(number), "heading")
                badge.config(bg=self.surface, width=2)
                badge.pack(side="left", padx=(2 * GAP, GAP), pady=GAP)
                if action:
                    text_, command = self.step_action(action)
                    button = self.button(card, text_, command)
                    button.config(width=16)
                    button.pack(side="right", padx=GAP, pady=GAP)
                    if action == "legacy":
                        self.legacy_button = button
                words = self.wrap_label(self.label(card, text))
                words.config(bg=self.surface)
                words.pack(side="left", fill="x", expand=True, pady=GAP + 4)
            if topic["section"] == "help" and "check" in [a for _, a in topic["steps"]]:
                self.recovery_label = self.wrap_label(self.label(self.body, "", "small", True))
                self.recovery_label.pack(fill="x")
            self.guide_footer(indices, position)
            return
        flexible = bool(topic.get("map"))
        background = self.surface if flexible else self.bg
        card = tk.Frame(self.body, bg=background, highlightbackground=self.border,
                        highlightthickness=1 if flexible else 0)
        card.pack(fill="both" if flexible else "x", expand=flexible)
        content = tk.Frame(card, bg=background)
        content.pack(fill="both" if flexible else "x", expand=flexible,
                     padx=3 * GAP if flexible else 0, pady=3 * GAP if flexible else 0)
        if topic.get("map"):
            self.ceiling_map(content)
        else:
            if topic.get("visual"):
                visual = self.guide_visual(content, topic["visual"])
            for paragraph in topic["text"].split("\n\n"):
                self.wrap_label(self.label(content, paragraph)).pack(fill="x", pady=(0, 2 * GAP))
        if topic.get("actions"):
            self.note(content, "Try it: these buttons change the room lights.")
            actions = self.row_buttons(
                content,
                [("Lights on (Fid)", self.lights_on, False),
                 ("Show Gradient", lambda: self.apply("gradient", immediate=True), False),
                 ("Go to Lights  ›", lambda: self.open_advanced("lighting"), False)],
            )
            actions[1]._gradient = True
            self.light_buttons.extend(actions[:2])
            self.feedback_card(content, padding=8)
            if topic.get("visual"):
                self.light_feedback_card.pack_configure(side="bottom", before=visual)
            self.update_light_buttons()
        self.guide_footer(indices, position)

    def guide_footer(self, indices, position):
        everything = "All help topics" if self.guide_family == "help" else "All tour stops"
        buttons = self.row_buttons(
            self.footer,
            [(everything, lambda: self.choose_guide(-1), False),
             ("Previous", lambda: self.change_guide(-1), False),
             ("Next", lambda: self.change_guide(1), False)],
        )
        self.footer_status.pack_forget()
        navigation = buttons[0].master
        self.guide_footer_navigation = navigation
        navigation.pack_configure(pady=GAP)
        buttons[1].config(state="normal" if position else "disabled")
        buttons[2].config(state="normal" if position < len(indices) - 1 else "disabled")
        for button, kind in zip(buttons, ("chevron-left", "chevron-left", "chevron-right")):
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
        self.rebuild_advanced_detail()

    def close_support(self):
        self.support_open = self.support_commands_visible = False
        self.support_step = 0
        self.rebuild_advanced_detail()

    def toggle_support_commands(self):
        self.support_commands_visible = not self.support_commands_visible
        self.rebuild_advanced_detail()

    def change_support_step(self, delta):
        steps = reference(SUPPORT[self.support_page][0])["steps"]
        self.support_step = max(0, min(len(steps) - 1, self.support_step + delta))
        self.rebuild_advanced_detail()

    def ceiling_map(self, parent):
        families = CEILING_MAP["families"]
        selected = families[0]
        selected_cell = None
        columns, rows = CEILING_MAP["grid"]["columns"], CEILING_MAP["grid"]["rows"]
        layout = tk.Frame(parent, bg=parent.cget("bg"))
        layout.pack(fill="both", expand=True)
        rail = tk.Frame(layout, bg=parent.cget("bg"), width=270)
        rail.pack(side="right", fill="y", padx=(20, 0))
        rail.pack_propagate(False)
        plot = tk.Frame(layout, bg=parent.cget("bg"))
        plot.pack(side="left", fill="both", expand=True)

        def plot_geometry():
            width, height = canvas.winfo_width() - 60, canvas.winfo_height() - 44
            cell = max(0, min(width / columns, height / rows))
            left, top = 42 + (width - columns * cell) / 2, 12 + (height - rows * cell) / 2
            return left, top, left + columns * cell, top + rows * cell, cell

        def draw(event=None):
            width, height = canvas.winfo_width(), canvas.winfo_height()
            if width < 150 or height < 80:
                return
            canvas.delete("all")
            left, top, right, bottom, cell = plot_geometry()
            for column in range(columns + 1):
                x = left + column * cell
                canvas.create_line(x, top, x, bottom, fill=self.border, tags="grid")
                if column < columns:
                    canvas.create_text(
                        x + cell / 2, bottom + 18, text="R%d" % (column + 1),
                        font=(self.font_family, 12), fill=self.muted,
                    )
            for row in range(rows + 1):
                y = bottom - row * cell
                canvas.create_line(left, y, right, y, fill=self.border, tags="grid")
                if row < rows:
                    canvas.create_text(
                        left - 20, y - cell / 2, text="C%d" % (row + 1),
                        font=(self.font_family, 12), fill=self.muted,
                    )
            half = min(10, cell / 4)
            for fixture in CEILING_MAP.get("fixtures", []):
                for position in fixture["positions"]:
                    column, row = position["cell"]
                    x = left + (column - 1 + position["u"]) * cell
                    y = bottom - (row - 1 + position["v"]) * cell
                    tags = ("fixture", fixture["kind"], position["reference_id"])
                    if fixture["kind"] in ("troffer", "hvac"):
                        canvas.create_rectangle(
                            x - half, y - half, x + half, y + half,
                            outline=self.border, tags=tags,
                        )
                    if fixture["kind"] == "hvac":
                        for offset in (-half / 3, half / 3):
                            canvas.create_line(
                                x - half * .7, y + offset, x + half * .7, y + offset,
                                fill=self.border, tags=tags,
                            )
                    elif fixture["kind"] == "sprinkler":
                        canvas.create_line(x - half, y, x + half, y, fill=self.border, tags=tags)
                        canvas.create_line(x, y - half, x, y + half, fill=self.border, tags=tags)
            radius = min(8, max(4, cell / 5))
            for position in selected["positions"]:
                column, row = position["cell"]
                x = left + (column - 1 + position["u"]) * cell
                y = bottom - (row - 1 + position["v"]) * cell
                canvas.create_oval(
                    x - radius, y - radius, x + radius, y + radius,
                    fill=selected["colours"][self.theme], outline=self.ink,
                    width=3 if selected_cell == (column, row) else 1,
                    tags=("sensor", position["reference_id"]),
                )

        def choose(family):
            nonlocal selected, selected_cell
            selected = family
            selected_cell = None
            detail.config(text="%s · %d positions\nTap a cell or marker.\n%s" % (
                family["label"], len(family["positions"]), family["description"]
            ))
            for button, candidate in zip(buttons, families):
                active = candidate is selected
                button.config(
                    font=(self.font_family, 17, "bold" if active else "normal"),
                    bg=self.control, fg=self.ink,
                    highlightbackground=self.control,
                    activebackground=self.pressed_colour(), activeforeground=self.ink,
                )
            draw()

        def inspect_cell(event):
            nonlocal selected_cell
            left, top, right, bottom, cell = plot_geometry()
            hits = canvas.find_overlapping(event.x - 1, event.y - 1, event.x + 1, event.y + 1)
            references = {tag for item in hits if "sensor" in canvas.gettags(item)
                          for tag in canvas.gettags(item)}
            position = next((point for point in selected["positions"]
                             if point["reference_id"] in references), None)
            if position:
                column, row = position["cell"]
            else:
                if not (left <= event.x < right and top <= event.y < bottom):
                    return
                column = min(columns, int((event.x - left) / cell) + 1)
                row = min(rows, int((bottom - event.y) / cell) + 1)
                position = next((point for point in selected["positions"]
                                 if point["cell"] == [column, row]), None)
            selected_cell = (column, row)
            reference = ("Reference " + position["reference_id"] if position
                         else "No registered position")
            detail.config(text="%s · R%dC%d\n%s\n%s" % (
                selected["label"], column, row, reference, selected["description"]
            ))
            draw()

        buttons = []
        for family in families:
            slot = tk.Frame(rail, bg=rail.cget("bg"), height=52)
            slot.pack(fill="x", pady=(0, 8))
            slot.pack_propagate(False)
            button = self.button(slot, family["label"], lambda family=family: choose(family))
            button.config(font=(self.font_family, 17), pady=8)
            button.pack(fill="both", expand=True)
            buttons.append(button)
        detail = self.wrap_label(self.label(rail, size=14))
        detail.pack(fill="x", pady=(4, 0))
        canvas = tk.Canvas(
            plot, height=220, bg=parent.cget("bg"),
            highlightthickness=0, borderwidth=0,
        )
        canvas.pack(fill="both", expand=True)
        canvas.bind("<Configure>", draw)
        canvas.bind("<ButtonRelease-1>", inspect_cell)
        self.wrap_label(self.label(
            parent, CEILING_MAP["orientation"] + " " + CEILING_MAP["note"], 13, True
        )).pack(side="bottom", fill="x", pady=(6, 0), before=layout)
        choose(selected)

    def guide_visual(self, parent, kind):
        canvas = tk.Canvas(
            parent, height=60 if kind == "channels" else 190, bg=parent.cget("bg"),
            highlightthickness=0, borderwidth=0,
        )
        canvas.pack(fill="x", pady=(0, 6 if kind == "channels" else 10))

        def draw(event=None):
            width = canvas.winfo_width()
            if width < 150:
                return
            canvas.delete("all")
            if kind == "channels":
                cell = width / len(CHANNELS)
                for index, (name, colour) in enumerate(zip(CHANNELS, CHANNEL_COLOURS)):
                    left, right = index * cell + 8, (index + 1) * cell - 8
                    canvas.create_rectangle(left, 4, right, 24, fill=colour, outline="")
                    canvas.create_text(
                        (left + right) / 2, 42, text=name,
                        font=(self.font_family, 13), fill=self.ink,
                    )
            elif kind == "distance":
                for center, name, columns, rows in (
                    (width / 4, "COMBO", 8, 8),
                    (width * 3 / 4, "IRMA", 25, 20),
                ):
                    canvas.create_text(
                        center, 18,
                        text="%s · %d × %d · %d cells" % (name, columns, rows, columns * rows),
                        font=(self.font_family, 16), fill=self.ink,
                    )
                    cell = 120 / rows
                    left, top = center - columns * cell / 2, 38
                    for column in range(columns + 1):
                        x = left + column * cell
                        canvas.create_line(
                            x, top, x, top + rows * cell, fill=self.muted, tags=name.lower()
                        )
                    for row in range(rows + 1):
                        y = top + row * cell
                        canvas.create_line(
                            left, y, left + columns * cell, y, fill=self.muted, tags=name.lower()
                        )
                canvas.create_text(
                    width / 2, 176, text="Distance samples · schematic examples, no live readings",
                    font=(self.font_family, 12), fill=self.muted,
                )

        canvas.bind("<Configure>", draw)
        return canvas
