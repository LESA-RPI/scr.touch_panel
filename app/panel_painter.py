"""Draws the page descriptions of panel_pages.py on the touch panel, from the blocks in panel_widgets.py.

One paint_ method per kind of block. Each fills a slot and returns change(block), which updates what it drew.
The spaces between blocks are set here and nowhere else."""

import os
import tkinter as tk

from panel_common import GAP, TOUCH, enabled, update
from panel_remote import COMMANDS, blockers

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def shape(block):
    """Blocks of the same shape are changed in place; any other difference draws the block afresh."""
    return (block["is"], block.get("title"), len(block.get("items", ())), block.get("columns"),
            any(item.get("note") for item in block["items"]) if block["is"] == "buttons" else None)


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
            for index, (slot, block) in enumerate(zip(self.slots, blocks)):
                space = 0 if index == 0 else GAP * space_between(blocks[index - 1]["is"], block["is"])
                if self.across:
                    slot.pack(side="left", padx=(2 * space, 0))
                else:
                    slot.pack(fill="x", pady=(space, 0))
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
            paintings.append(Painting(self, slot))
            paintings[-1].frame.grid(row=0, column=index, sticky="nsew", padx=(4 * GAP if index else 0, 0))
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
        now = {}
        button = self.button(slot, block["text"], lambda: self.press(now["item"]))
        button.pack(fill="x")

        def change(block):
            now["item"] = block
            update(button, text=block["text"], state=enabled(not block["why"]))
        return change

    def paint_buttons(self, slot, block, across):
        changes = []
        for index, item in enumerate(block["items"]):
            row, column = divmod(index, block["columns"])
            slot.columnconfigure(column, weight=1, uniform="buttons")
            cell = tk.Frame(slot, bg=slot.cget("bg"))
            cell.grid(row=row, column=column, sticky="nsew", padx=(GAP if column else 0, 0), pady=(GAP if row else 0, 0))
            changes.append((self.paint_button(cell, item, across), item["note"] and self.note(cell)))

        def change(block):
            for (button, note), item in zip(changes, block["items"]):
                button(item)
                if note:
                    update(note, text=item["note"], fg=self.tone(item["tone"]))
        return change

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
            self.status_text.set(self.do(item))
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
        """Bring the open page up to date. Safe to call at any time and cheap when nothing changed."""
        if self.painting is not None and self.painting.frame.winfo_exists():
            self.painting.show(self.describe(self.page))
