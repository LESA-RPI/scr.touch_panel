"""Draws the page descriptions of panel_pages.py on the touch panel, from the blocks in panel_widgets.py.

One paint_ method per kind of block. Each fills a slot and returns change(block), which updates what it drew.
The spaces between blocks are set here and nowhere else."""

import os
import tkinter as tk

from panel_common import GAP, TOUCH, enabled, update
from touch_slider import TouchSlider
from panel_remote import COMMANDS, blockers

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def shape(block):
    """Blocks of the same shape are changed in place; any other difference draws the block afresh."""
    if block["is"] == "row":  # its buttons may come and go; the words beside them stay where they are
        return "row"
    return (block["is"], block.get("title"), len(block.get("items", ())), block.get("columns"),
            any(item.get("note") for item in block["items"]) if block["is"] in ("buttons", "tabs") else None)


def space_between(above, below):
    """In steps of GAP: a new part stands apart, things of a kind sit together. app.css has the same rule."""
    return 3 if "group" in (above, below) else 1 if above == below else 2


class Painting:
    """Blocks drawn in a frame, below each other or `across`. show() again changes only what differs."""

    def __init__(self, panel, parent, across=False):
        self.panel, self.across = panel, across
        self.frame = tk.Frame(parent, bg=parent.cget("bg"))
        self.blocks, self.slots, self.changes = [], [], []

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
            for index, (slot, block) in sorted(enumerate(zip(self.slots, blocks)), key=lambda one: not one[1][1].get("foot")):
                space = 0 if index == 0 else GAP * space_between(blocks[index - 1]["is"], block["is"])
                if self.across:
                    slot.pack(side="left", padx=(2 * space, 0))
                else:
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

    def paint_group(self, slot, block, across):
        header = tk.Frame(slot, bg=slot.cget("bg"))
        header.pack(fill="x", pady=(0, GAP))
        self.label(header, block["title"], "heading").pack(side="left")
        side, body = Painting(self, header, across=True), Painting(self, slot)
        side.frame.pack(side="right")
        body.frame.pack(fill="x")
        return lambda block: (side.show(block["side"]), body.show(block["blocks"]))

    def paint_columns(self, slot, block, across):
        paintings = []
        for index, width in enumerate(block["widths"]):
            slot.columnconfigure(index, weight=width, uniform="columns")
            slot.rowconfigure(0, weight=1)
            paintings.append(Painting(self, slot))
            paintings[-1].frame.grid(row=0, column=index, sticky="nsew", padx=(3 * GAP if index else 0, 0))
        return lambda block: [painting.show(part) for painting, part in zip(paintings, block["items"])]

    def paint_text(self, slot, block, across):
        label = self.label(slot, size=block["size"])
        label.pack(fill="x")
        if not across:
            self.wrap_label(label)
        return lambda block: update(label, text=block["text"], fg=self.tone(block["tone"]))

    def paint_values(self, slot, block, across):
        rows = [self.value_row(slot)[1:] for _ in block["items"]]

        def change(block):
            for (name, value), item in zip(rows, block["items"]):
                update(name, text=item["name"])
                update(value, text=item["value"], fg=self.tone(item["tone"]))
        return change

    def paint_button(self, slot, block, across):
        now, big = {}, block.get("big")
        button = self.button(slot, block["text"], lambda: self.press(now["item"]), size="title" if big else "body")
        button.pack(fill="both", expand=True)

        def change(block):
            now["item"] = block
            ready, current = not block["why"], block.get("current")
            # What opens a page has an arrow; what does something has not.
            icon = block.get("icon") or ("chevron-right" if block.get("go") and current is None else "")
            ink, fill = (self.selected_ink, self.accent) if current else (self.ink, self.control)
            update(button, text=block.get("verb") or block["text"], state=enabled(ready), fg=ink, activeforeground=ink, bg=fill,
                   activebackground=fill if current else self.pressed_colour(), highlightbackground=fill,
                   highlightcolor=self.ink if self.keyboard_navigation else fill,
                   image=self.icon(icon, ink if ready else self.muted, 40 if big else 20) if icon else "",
                   compound="top" if big else "left" if block.get("icon") else "right")
        return change

    def paint_buttons(self, slot, block, across):
        changes = []
        for index, item in enumerate(block["items"]):
            row, column = divmod(index, block["columns"])
            slot.columnconfigure(column, weight=1, uniform="buttons")
            slot.rowconfigure(row, minsize=130 if block.get("big") else 0)
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=row, column=column, sticky="nsew", padx=(GAP if column else 0, 0), pady=(GAP if row else 0, 0))
            note = item["note"] and self.note(cell, side="bottom")
            changes.append((self.paint_button(cell, dict(item, big=block.get("big")), across), note))

        def change(block):
            for (button, note), item in zip(changes, block["items"]):
                button(item)
                if note:
                    update(note, text=item["note"], fg=self.tone(item["tone"]))
        return change

    paint_tabs = paint_buttons

    def paint_level(self, slot, block, across):
        changes = []
        for column, item in zip((0, 2), block["items"]):
            slot.columnconfigure(column, weight=1, uniform="level")
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=0, column=column, sticky="nsew")
            changes.append(self.paint_button(cell, item, across))
        slot.columnconfigure(1, minsize=104)
        level = self.label(slot, size="heading")
        level.grid(row=0, column=1)
        return lambda block: ([change(item) for change, item in zip(changes, block["items"])], update(level, text=block["text"]))

    def paint_row(self, slot, block, across):
        """The right side keeps its width whether or not it has buttons, so the words never move."""
        slot.columnconfigure(0, weight=1)
        slot.columnconfigure(1, minsize=230)
        slot.rowconfigure(0, minsize=TOUCH)
        words = tk.Frame(slot, bg=slot.cget("bg"))
        words.grid(row=0, column=0, sticky="new", padx=(0, 2 * GAP))
        title, detail = self.text(words), self.text(words, size="small", muted=True)
        title.config(font=self.font(bold=True))
        side = Painting(self, slot)
        side.frame.grid(row=0, column=1, sticky="new")

        def change(block):
            update(title, text=block["title"], fg=self.tone(block["tone"]))
            update(detail, text=block["text"])
            side.show(block["items"])
        return change

    def paint_card(self, slot, block, across):
        card = self.card(slot)
        card.pack(fill="both", expand=True)
        inner = Painting(self, card)
        inner.frame.pack(fill="both", expand=True, padx=2 * GAP, pady=2 * GAP)
        return lambda block: inner.show(block["blocks"])

    def paint_cards(self, slot, block, across):
        changes = []
        for card, item in zip(self.card_grid(slot, len(block["items"]), below=GAP), block["items"]):
            top = tk.Frame(card, bg=card.cget("bg"))
            top.pack(fill="x", padx=2 * GAP, pady=(GAP, 0))
            self.label(top, item["text"], "heading").pack(side="left")
            mark = self.label(top, size="small")
            mark.pack(side="right")
            self.text(card, item["note"], "small", True, padx=2 * GAP)
            if item["mix"]:
                bars = tk.Frame(card, bg=card.cget("bg"), height=36)
                bars.pack(fill="x", padx=2 * GAP, pady=(GAP // 2, 0))
                for index, (value, colour) in enumerate(item["mix"]):
                    tk.Frame(bars, bg=colour).place(relx=index / 8, rely=1, relwidth=0.118, relheight=max(0.06, value / 100), anchor="sw")
            cell = tk.Frame(card, bg=card.cget("bg"))
            cell.pack(side="bottom", fill="x", padx=2 * GAP, pady=GAP)
            changes.append((self.paint_button(cell, dict(item, current=None), across), mark))
        return lambda block: [(button(dict(item, current=None)), update(mark, text="Current" if item["current"] else ""))
                              for (button, mark), item in zip(changes, block["items"])]

    def drag(self, parent, item, upright=False):
        """The part to drag. It moves the panel's own value; bind_slider sends it."""
        scale = TouchSlider(parent, variable=self.slider_value(item), from_=item["high" if upright else "low"],
                            to=item["low" if upright else "high"], resolution=item["step"], length=200,
                            orient="vertical" if upright else "horizontal", background=parent.cget("bg"),
                            track=self.control, accent=self.accent, border=self.border, ink=self.ink)
        self.bind_slider(scale, item["do"])
        return scale

    def paint_slider(self, slot, block, across):
        card = self.card(slot)
        card.pack(fill="x")
        row = self.fixed(card, height=64, fill="x", padx=2 * GAP, pady=(GAP // 2, 0))
        nudges = []
        for words, sign in (("+", 1), ("−", -1)):
            area = self.fixed(row, 64, side="right", fill="y", padx=(GAP, 0))
            nudges.append(self.button(area, words, lambda sign=sign: self.nudge_slider(block, sign)))
            nudges[-1].pack(fill="both", expand=True)
        name = tk.Frame(row, bg=row.cget("bg"))
        name.pack(side="left", padx=(0, 2 * GAP))
        self.label(name, block["name"]).pack(anchor="w")
        self.label(name, "{:,} to {:,}".format(block["low"], block["high"]), "small", True).pack(anchor="w")
        value = self.label(row, size="title")
        value.config(textvariable=self.slider_value(block))
        value.pack(side="left")
        self.label(row, block["unit"], muted=True).pack(side="left", padx=GAP, anchor="s", pady=GAP)
        scale = self.drag(card, block)
        scale.pack(fill="x", padx=2 * GAP, pady=(GAP // 2, 0))
        return lambda block: [update(part, state=enabled(not block["why"])) for part in nudges + [scale]]

    def paint_mixer(self, slot, block, across):
        """Several sliders side by side, each in its own colour."""
        scales = []
        slot.rowconfigure(0, weight=1)
        for index, item in enumerate(block["items"]):
            slot.columnconfigure(index, weight=1, uniform="mixer")
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=0, column=index, sticky="nsew", padx=4)
            self.label(cell, item["name"]).pack()
            tk.Frame(cell, height=GAP, bg=item["colour"]).pack(fill="x", pady=GAP)
            number = self.label(cell)
            number.config(textvariable=self.slider_value(item))
            number.pack()
            scales.append(self.drag(cell, item, upright=True))
            scales[-1].pack(fill="both", expand=True)
        return lambda block: [update(scale, state=enabled(not item["why"])) for scale, item in zip(scales, block["items"])]

    def paint_clock(self, slot, block, across):
        clock = self.label(slot, size="figure")
        clock.config(textvariable=self.visitor_time)
        clock.pack(anchor="w")
        self.text(slot, size="heading").config(textvariable=self.visitor_date)
        return lambda block: None

    def paint_weather(self, slot, block, across):
        self.weather_contents(slot)
        return lambda block: None

    def paint_choice(self, slot, block, across):
        row = self.fixed(slot, height=TOUCH, fill="x") if not across else slot
        if block["title"]:
            self.label(row, block["title"]).pack(side="left")
        now = {}
        menu = self.selector(row, [item["text"] for item in block["items"]], block["now"],
                             lambda text: (menu._value.set(now["block"]["now"]),  # the panel says when it has changed
                                           self.press(next(item for item in now["block"]["items"] if item["text"] == text))))
        menu.pack(side="right", fill="y")
        note = self.note(slot) if block["note"] else None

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
        canvas = tk.Canvas(slot, height=180, width=10, bg=self.bg, bd=0, highlightthickness=0)
        canvas.pack(fill="x")
        note, now = self.note(slot), {}

        def draw(event=None):
            chart = now["chart"]
            canvas.delete("all")
            left, right, top, bottom = 72, canvas.winfo_width() - 5, 14, 150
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
        update(self.idle_lights, text=self.lights_now())
        if self.painting is not None and self.painting.frame.winfo_exists():
            self.painting.show(self.describe(self.page))
