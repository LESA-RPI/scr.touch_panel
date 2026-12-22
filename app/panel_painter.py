"""Draws the page descriptions of panel_pages.py on the touch panel, from the blocks in panel_widgets.py.

One paint_ method per kind of block. Each fills a slot and returns change(block), which updates what it drew.
The spaces between blocks are set here and nowhere else."""

import os
import tkinter as tk

import panel_icons
from panel_common import GAP, TOUCH, enabled, update
from touch_slider import TouchSlider
from panel_remote import COMMANDS, blockers

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


PAD = 20  # inside a card
RULED = ("choice", "row")  # lines of a list: a thin rule between any two of them


def shape(block):
    """Blocks of the same shape are changed in place; any other difference draws the block afresh."""
    if block["is"] == "row":  # its buttons may come and go; the words beside them stay where they are
        return "row"
    items = block.get("items", ())
    return (block["is"], block.get("title"), len(items), block.get("columns"), block.get("focus"),
            any(item.get("note") for item in items) if block["is"] == "buttons" else None)


def say(item, value):
    """A slider's value in words, such as "Warm, 2,700 K". The website's say() (blocks.js) does the same."""
    word = next((word + ", " for below, word in item["words"] if value < below), "")
    return item["shown"] or "%s%s%s" % (word, "{:,}".format(round(value / item["per"])), item["unit"])


class Painting:
    """Blocks drawn in a frame, below each other or `across`. show() again changes only what differs."""

    def __init__(self, panel, parent, across=False):
        self.panel, self.across = panel, across
        self.frame = tk.Frame(parent, bg=parent.cget("bg"))
        self.blocks, self.slots, self.changes, self.rules = [], [], [], []

    def show(self, blocks):
        if blocks == self.blocks:
            return
        if len(blocks) != len(self.blocks):
            if self.panel.press_active and self.blocks:
                return  # never replace a button under a finger; the next look comes soon
            for slot in self.slots:
                slot.destroy()
            self.slots = [tk.Frame(self.frame, bg=self.frame.cget("bg")) for _ in blocks]
            # The foot first: it keeps its place when the rest needs more than there is.
            for rule in self.rules:
                rule.destroy()
            self.rules = []
            for index, (slot, block) in sorted(enumerate(zip(self.slots, blocks)), key=lambda one: not one[1][1].get("foot")):
                above = blocks[index - 1]["is"] if index else None
                space = 2 * GAP if index else 0
                if self.across:
                    slot.pack(side="left", padx=(space, 0))
                else:
                    if above in RULED and block["is"] in RULED:
                        space = GAP
                        self.rules.append(tk.Frame(self.frame, height=1, bg=self.panel.border))
                        self.rules[-1].pack(fill="x", pady=(space, 0))
                    slot.pack(side="bottom" if block.get("foot") else "top", pady=(space, 0),
                              **(dict(fill="both", expand=True) if block.get("fill") else dict(fill="x")))
            self.blocks, self.changes = [None] * len(blocks), [None] * len(blocks)
        for index, (block, old) in enumerate(zip(blocks, self.blocks)):
            if block == old:
                continue
            if old is None or shape(block) != shape(old):
                if self.panel.press_active and old is not None:
                    continue
                for child in self.slots[index].winfo_children():
                    child.destroy()
                self.changes[index] = getattr(self.panel, "paint_" + block["is"])(self.slots[index], block, self.across)
            self.changes[index](block)
            self.blocks[index] = block


class PanelPainter:
    painting = None

    def paint(self, parent, blocks, across=False):
        painting = Painting(self, parent, across)
        painting.show(blocks)
        return painting

    def tone(self, name):
        return {"muted": self.muted, "good": self.good, "warning": self.warning}.get(name, self.ink)

    def paint_card(self, slot, block, across):
        card = self.card(slot)
        card.pack(fill="both", expand=True)
        side = None
        if block["title"]:
            # As tall as a button, so what is at the right may come and go.
            header = self.fixed(card, height=TOUCH, fill="x", padx=PAD, pady=(GAP, 0))
            self.label(header, block["title"], "heading").pack(side="left")
            side = Painting(self, header, across=True)
            side.frame.pack(side="right")
        body = Painting(self, card)
        body.frame.pack(fill="both", expand=True, padx=PAD, pady=(GAP // 2 if side else PAD, PAD))
        return lambda block: (side and side.show(block["side"]), body.show(block["blocks"]))

    def paint_columns(self, slot, block, across):
        paintings = []
        slot.rowconfigure(0, weight=1)
        for index, width in enumerate(block["widths"]):
            slot.columnconfigure(index, weight=width, uniform="columns")
            paintings.append(Painting(self, slot))
            paintings[-1].frame.grid(row=0, column=index, sticky="nsew", padx=(2 * GAP if index else 0, 0))
        return lambda block: [painting.show(part) for painting, part in zip(paintings, block["items"])]

    def paint_text(self, slot, block, across):
        label = self.label(slot, size=block["size"])
        label.pack(fill="x")
        if across:
            label.config(wraplength=420, justify="right")
        else:
            self.wrap_label(label)
        return lambda block: update(label, text=block["text"], fg=self.tone(block["tone"]))

    def paint_values(self, slot, block, across):
        rows = []
        slot.columnconfigure(1, weight=1)
        for index in range(len(block["items"])):
            if index:
                tk.Frame(slot, height=1, bg=self.border).grid(row=2 * index, column=0, columnspan=2, sticky="ew", pady=5)
            name, value = self.label(slot, muted=True), self.wrap_label(self.label(slot))
            value.config(anchor="e", justify="right")
            name.grid(row=2 * index + 1, column=0, sticky="nw", padx=(0, 2 * GAP))
            value.grid(row=2 * index + 1, column=1, sticky="ew")
            rows.append((name, value))

        def change(block):
            for (name, value), item in zip(rows, block["items"]):
                update(name, text=item["name"])
                update(value, text=item["value"], fg=self.tone(item["tone"]))
        return change

    def paint_figures(self, slot, block, across):
        """A few numbers to read at a glance."""
        found = []
        for index in range(len(block["items"])):
            row, column = divmod(index, block["columns"])
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=row, column=column, sticky="nw", pady=(GAP if row else 0, 0))
            value, name = self.label(cell, size="title"), self.label(cell, size="small", muted=True)
            value.pack(anchor="w")
            name.pack(anchor="w")
            found.append((value, name))
        slot.columnconfigure(tuple(range(block["columns"])), weight=1, uniform="figures")
        return lambda block: [(update(value, text=item["value"]), update(name, text=item["name"]))
                              for (value, name), item in zip(found, block["items"])]

    def paint_button(self, slot, block, across=False, quiet=False):
        now, big = {}, block.get("big")
        button = self.button(slot, block["text"], lambda: self.press(now["item"]), size="heading" if big else "body")
        button.pack(fill="both", expand=True)
        self.explain(button, now)
        if quiet:
            button.config(padx=0)

        def change(block):
            now["item"] = block
            ready, current = not block["why"], block.get("current")
            # What opens a page has an arrow; what does something has not.
            icon = block.get("icon") or ("chevron-right" if block.get("go") else "")
            ink, fill = (self.selected_ink, self.accent) if current else (
                self.ink, slot.cget("bg") if quiet else self.control if ready else self.bg)
            update(button, text=("  " if icon and block.get("icon") else "") + block["text"] + ("  " if icon and not block.get("icon") else ""),
                   state=enabled(ready), fg=ink, activeforeground=ink, bg=fill,
                   activebackground=fill if current else self.pressed_colour(), highlightbackground=fill,
                   highlightcolor=self.ink if self.keyboard_navigation else fill,
                   image=self.icon(icon, ink if ready else self.muted, 32 if big else 26 if block.get("icon") else 20) if icon else "",
                   compound="left" if block.get("icon") else "right")
        return change

    def explain(self, widget, now):
        """Touching what is grey says why, at the bottom of the screen."""
        widget.bind("<ButtonPress-1>", lambda event: now["item"]["why"] and self.status_text.set(now["item"]["why"]), add="+")

    def paint_buttons(self, slot, block, across):
        changes = []
        for index, item in enumerate(block["items"]):
            row, column = divmod(index, block["columns"])
            slot.columnconfigure(column, weight=1, uniform="buttons")
            slot.rowconfigure(row, weight=1, minsize=140 if block.get("big") else TOUCH)
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=row, column=column, sticky="nsew", padx=(GAP if column else 0, 0), pady=(GAP if row else 0, 0))
            note = item["note"] and self.note(cell, side="bottom")
            changes.append((self.paint_button(cell, dict(item, big=block.get("big"))), note))

        def change(block):
            for (button, note), item in zip(changes, block["items"]):
                button(item)
                if note:
                    update(note, text=item["note"], fg=self.tone(item["tone"]))
        return change

    def paint_ends(self, slot, block, across):
        row = self.fixed(slot, height=TOUCH, fill="x")
        changes = []
        for index in range(len(block["items"])):
            cell = tk.Frame(row, bg=row.cget("bg"))
            cell.pack(side="right" if index else "left", fill="y")
            changes.append(self.paint_button(cell, block["items"][index], quiet=True))
        return lambda block: [change(item) for change, item in zip(changes, block["items"])]

    def paint_tabs(self, slot, block, across):
        """Parts of a page: the open one is the paper the page is on."""
        bar = self.fixed(slot, height=TOUCH + 8, bg=self.control, fill="x")
        tabs = []
        for index, item in enumerate(block["items"]):
            cell = self.fixed(bar, bg=self.control)
            cell.place(relx=index / len(block["items"]), y=4, x=4, relwidth=1 / len(block["items"]), width=-8, height=TOUCH)
            tabs.append(self.button(cell, item["text"], lambda index=index: self.go(block["items"][index]["go"])))
            tabs[-1].pack(fill="both", expand=True)

        def change(block):
            for tab, item in zip(tabs, block["items"]):
                self.mark_place(tab, item["current"], self.surface, self.control)
        return change

    def mark_place(self, button, here, colour, elsewhere):
        """Where you are, in tabs and the rail: bold on `colour`, never blue."""
        fill = colour if here else elsewhere
        update(button, font=self.font(bold=here), bg=fill, highlightbackground=fill, highlightcolor=fill)

    def paint_tiles(self, slot, block, across):
        """Looks to choose from: the whole tile is the button."""
        changes = []
        for index, item in enumerate(block["items"]):
            row, column = divmod(index, block["columns"])
            slot.columnconfigure(column, weight=1, uniform="tiles")
            tile = tk.Frame(slot, bg=self.control, cursor="arrow")
            tile.grid(row=row, column=column, sticky="nsew", padx=(GAP if column else 0, 0), pady=(GAP if row else 0, 0))
            button = self.paint_button(self.fixed(tile, height=TOUCH, bg=self.control, fill="x"), dict(item, note=""))
            press = tile.winfo_children()[0].winfo_children()[0]
            press.config(anchor="w")
            note = self.wrap_label(self.label(tile, item["note"], "small", True))
            note.pack(fill="x", padx=2 * GAP)
            paper = tk.Frame(tile, bg=self.surface, height=40)
            paper.pack(side="bottom", fill="x", padx=2 * GAP, pady=(GAP, 2 * GAP))
            count = len(item["picture"])
            for at, (value, colour) in enumerate(item["picture"]):
                tk.Frame(paper, bg=colour).place(relx=(at + 0.1) / count, rely=1, relwidth=0.8 / count,
                                                 relheight=0.9 * max(0.05, value / 100), anchor="sw")
            for part in (tile, note, paper, *paper.winfo_children()):
                part.bind("<ButtonRelease-1>", lambda event, press=press: press.invoke())
                part.bind("<ButtonPress-1>", lambda event, press=press: press.event_generate("<ButtonPress-1>") if press.cget("state") == "disabled" else None)
            changes.append((button, tile, note))

        def change(block):
            for (button, tile, note), item in zip(changes, block["items"]):
                button(item)
                fill = self.accent if item["current"] else self.bg if item["why"] else self.control
                update(tile, bg=fill)
                update(note, bg=fill, fg=self.selected_ink if item["current"] else self.muted)
        return change

    def paint_row(self, slot, block, across):
        """The right side keeps its width whether or not it has buttons, so the words never move."""
        beside = block.get("beside")  # the buttons beside each other, on a line as wide as the page
        slot.columnconfigure(0, weight=1)
        slot.columnconfigure(1, minsize=230 * (2 if beside else 1))
        slot.rowconfigure(0, minsize=TOUCH)
        words = tk.Frame(slot, bg=slot.cget("bg"))
        words.grid(row=0, column=0, sticky="ew", padx=(0, 2 * GAP))
        title, detail = self.text(words), self.text(words, size="small", muted=True)
        title.config(font=self.font(bold=True))
        side = tk.Frame(slot, bg=slot.cget("bg"))
        side.grid(row=0, column=1, sticky="new")
        drawn = []

        def change(block):
            update(title, text=block["title"], fg=self.tone(block["tone"]))
            update(detail, text=block["text"])
            if len(drawn) != len(block["items"]):
                for child in side.winfo_children():
                    child.destroy()
                place = (lambda index: dict(width=220, side="right", padx=(GAP, 0))) if beside else (
                    lambda index: dict(fill="x", pady=(GAP if index else 0, 0)))
                drawn[:] = [self.paint_button(self.fixed(side, height=TOUCH, **place(index)), item)
                            for index, item in enumerate(block["items"])]
            for button, item in zip(drawn, block["items"]):
                button(item)
        return change

    def paint_steps(self, slot, block, across):
        changes = []
        slot.columnconfigure(1, weight=1)
        for index, item in enumerate(block["items"]):
            if index:
                tk.Frame(slot, height=1, bg=self.border).grid(row=2 * index, column=0, columnspan=3, sticky="ew", pady=GAP)
            slot.rowconfigure(2 * index + 1, minsize=TOUCH)
            self.label(slot, str(index + 1), "heading", True).grid(row=2 * index + 1, column=0, sticky="w", padx=(0, 2 * GAP))
            words = self.wrap_label(self.label(slot, item["text"]))
            words.grid(row=2 * index + 1, column=1, columnspan=1 if item["button"] else 2, sticky="ew")
            if item["button"]:
                cell = self.fixed(slot, 272, TOUCH)
                cell.grid(row=2 * index + 1, column=2, padx=(2 * GAP, 0))
                changes.append((index, self.paint_button(cell, item["button"])))
        return lambda block: [change(block["items"][index]["button"]) for index, change in changes]

    def drag(self, parent, item, upright=False):
        """The part to drag. It moves the panel's own value; bind_slider sends it."""
        scale = TouchSlider(parent, variable=self.slider_value(item), from_=item["high" if upright else "low"],
                            to=item["low" if upright else "high"], resolution=item["step"], length=120,
                            orient="vertical" if upright else "horizontal", background=parent.cget("bg"),
                            track=self.control, accent=item["colour"] or self.accent, thumb=self.slider_thumb,
                            colours=item["track"], edge=self.ink)
        self.bind_slider(scale, item["do"])
        return scale

    def value_label(self, parent, now, **look):
        """Says the value of the slider now["item"], also while it is being dragged."""
        label, variable = self.label(parent, **look), self.slider_value(now["item"])

        def follow(*unused):
            update(label, text=say(now["item"], variable.get()))
        trace = variable.trace_add("write", follow)
        label.bind("<Destroy>", lambda event: variable.trace_remove("write", trace))
        label._follow = follow
        return label

    def paint_slider(self, slot, block, across):
        now = {"item": block}
        top = tk.Frame(slot, bg=slot.cget("bg"))
        top.pack(fill="x")
        self.label(top, block["name"]).pack(side="left")
        value = self.value_label(top, now, bold=True)
        value.pack(side="right")
        row = self.fixed(slot, height=TOUCH, fill="x", pady=(GAP // 2, 0))
        nudges = []
        for words, sign, side in (("−", -1, "left"), ("+", 1, "right")):
            area = self.fixed(row, TOUCH + 8, side=side, fill="y")
            nudges.append(self.button(area, words, lambda sign=sign: self.nudge_slider(now["item"], sign), size="heading"))
            nudges[-1].pack(fill="both", expand=True)
        scale = self.drag(row, block)
        for part in nudges + [scale]:
            self.explain(part, now)
        scale.pack(fill="both", expand=True, padx=GAP)

        def change(block):
            now["item"] = block
            if not self.slider_drag and self.slider_value(block).get() != block["value"]:
                self.slider_value(block).set(block["value"])
            value._follow()
            for part in nudges + [scale]:
                update(part, state=enabled(not block["why"]))
            for part in nudges:
                fill = self.bg if block["why"] else self.control
                update(part, bg=fill, highlightbackground=fill)
        return change

    def paint_mixer(self, slot, block, across):
        """Several bars side by side, each in its own colour."""
        scales = []
        slot.rowconfigure(0, weight=1)
        for index, item in enumerate(block["items"]):
            slot.columnconfigure(index, weight=1, uniform="mixer")
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=0, column=index, sticky="nsew", padx=4)
            number = self.value_label(cell, {"item": item}, bold=True)
            number.pack()
            number._follow()
            scales.append(self.drag(cell, item, upright=True))
            scales[-1].pack(fill="both", expand=True)
            self.label(cell, item["name"], "small", True).pack()
        return lambda block: [update(scale, state=enabled(not item["why"])) for scale, item in zip(scales, block["items"])]

    def paint_clock(self, slot, block, across):
        large = block.get("large")
        line = tk.Frame(slot, bg=slot.cget("bg"))
        line.pack(anchor="w")
        digits = self.label(line, size="display" if large else "figure")
        digits.pack(side="left")
        half = self.label(line, size="title", muted=True)
        half.pack(side="left", anchor="s", padx=(GAP, 0), pady=(0, 36 if large else 14))
        date = self.label(slot, size="title" if large else "body", muted=not large)
        date.pack(anchor="w")

        def change(block):
            time, _, period = block["time"].partition(" ")
            update(digits, text=time)
            update(half, text=period)
            update(date, text=block["date"])
        return change

    def paint_weather(self, slot, block, across):
        size = 112 if block.get("large") else 64
        picture = tk.Label(slot, bg=slot.cget("bg"), bd=0)
        picture.pack(side="left", anchor="n", padx=(0, 2 * GAP), pady=(28 if size > 64 else 0, 0))
        words = tk.Frame(slot, bg=slot.cget("bg"))
        words.pack(side="left", anchor="n", fill="x", expand=True, pady=(28 if size > 64 else 0, 0))
        now = self.label(words, size="figure")
        if size > 64:  # on the idle clock, where there is no row of numbers beside it
            now.pack(anchor="w")
        condition, note = self.text(words), self.text(words, size="small", muted=True)

        def change(block):
            key = ("weather", block["icon"], self.theme, size)
            if key not in self.icon_cache:
                self.photo(key, panel_icons.weather(block["icon"], self.theme, size))
            update(picture, image=self.icon_cache[key])
            update(now, text=block["now"])
            update(condition, text=block["text"])
            update(note, text=block["note"])
        return change

    def paint_twin(self, slot, block, across):
        self.twin_view(slot, block["focus"], 430)  # the same at every stop: nothing moves
        return lambda block: None

    def paint_code(self, slot, block, across):
        self.command_block(slot, block["text"])
        return lambda block: None

    def paint_choice(self, slot, block, across):
        words = tk.Frame(slot, bg=slot.cget("bg"))
        words.pack(side="left", fill="x", expand=True)
        if block["title"]:
            self.label(words, block["title"]).pack(anchor="w")
        note = self.text(words, size="small", muted=True) if block["note"] else None
        now = {}
        place = self.fixed(slot, 220, TOUCH, side="right", padx=(2 * GAP if block["title"] else 0, 0))
        menu = self.selector(place, [item["text"] for item in block["items"]], block["now"],
                             lambda text: (menu._value.set(now["block"]["now"]),  # the panel says when it has changed
                                           self.press(next(item for item in now["block"]["items"] if item["text"] == text))))
        menu.pack(fill="both", expand=True)

        def change(block):
            now["block"] = block
            menu._value.set(block["now"])
            update(menu, state=enabled(any(not item["why"] for item in block["items"])))
            update(note, text=block["note"])
        return change

    def paint_picture(self, slot, block, across):
        name = block["name"]
        try:
            self.icon_cache[name] = self.icon_cache.get(name) or tk.PhotoImage(file=os.path.join(ASSETS, name + ".png"))
            # A white border keeps the code scannable in the dark theme too.
            tk.Label(slot, image=self.icon_cache[name], bg="#ffffff", bd=0, padx=8, pady=8).pack(anchor="w")
        except tk.TclError:
            pass  # the address below it says the same
        return lambda block: None

    def paint_chart(self, slot, block, across):
        """One thin line on three quiet rules, with a gap where nothing was read."""
        self.label(slot, block["title"]).pack(anchor="w", pady=(0, GAP))
        canvas = tk.Canvas(slot, height=164, width=10, bg=slot.cget("bg"), bd=0, highlightthickness=0)
        canvas.pack(fill="x")
        note, now = self.note(slot), {}

        def draw(event=None):
            chart = now["chart"]
            canvas.delete("all")
            left, right, top, bottom = 72, canvas.winfo_width() - 5, 12, 134
            font = self.font("small")
            for part in (0, 0.5, 1):
                y = bottom - (bottom - top) * part
                canvas.create_line(left, y, right, y, fill=self.border)
                canvas.create_text(left - 8, y, text="%d W" % (chart["top"] * part), anchor="e", fill=self.muted, font=font)
            for index, words in enumerate(chart["labels"]):
                part = index / (len(chart["labels"]) - 1)
                canvas.create_text(left + (right - left) * part, bottom + 16, text=words, fill=self.muted, font=font,
                                   anchor="w" if part == 0 else "e" if part == 1 else "center")
            run, step = [], (right - left) / (len(chart["points"]) - 1)
            for index, watts in enumerate(chart["points"] + [None]):
                if watts is not None:
                    run += [left + index * step, bottom - (bottom - top) * watts / chart["top"]]
                elif run:
                    if len(run) == 2:  # one reading alone is a dot
                        canvas.create_oval(run[0] - 4, run[1] - 4, run[0] + 4, run[1] + 4, fill=self.accent, width=0)
                    else:
                        canvas.create_line(*run, fill=self.accent, width=2, capstyle="round", joinstyle="round")
                    run = []

        def change(chart):
            now["chart"] = chart
            update(note, text=chart["summary"])
            draw()
        canvas.bind("<Configure>", draw)
        return change

    # ---------- What a touch does ----------

    def press(self, item):
        """A pressed button: open a page, ask first, or do it."""
        if item.get("go"):
            return self.go(item["go"])
        ask = item["ask"]
        if not ask:
            why = self.do(item)
            if why:
                self.status_text.set(why)
        elif not self.dialog_open():
            def confirmed(close, say):
                why = self.do(item)
                say(why) if why else close()
            self.confirmation_dialog(ask["title"] + "?", ask["text"], ask["title"], confirmed, ask["tick"])

    def do(self, item):
        """Run a command as the website would, by the same rules. Returns why not, or ""."""
        entry = COMMANDS[item["do"]]
        why = blockers(self, touch=True)[entry.needs]
        if not why:
            try:
                entry.run(self, item["args"])
            except (RuntimeError, ValueError) as error:
                why = str(error)
        self.refresh_page()
        return why

    def refresh_page(self):
        """Bring everything on screen up to date. Safe to call at any time and cheap when nothing changed."""
        self.update_navigation_buttons()
        if self.connection_badge is not None:
            self.update_connection_badges()
        if self.painting is not None and self.painting.frame.winfo_exists():
            self.painting.show(self.describe(self.address()))
            if self.page == "saver":
                self.install_wake_bindings()  # whatever is new wakes the panel too
