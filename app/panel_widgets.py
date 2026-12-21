"""The building blocks every page is made of: text, buttons, cards, rows, dialogs."""

import base64
import panel_icons
import tkinter as tk
from design_tokens import THEMES
from io import BytesIO
from panel_common import FONT, GAP, TEXT, TIPS, TOUCH
from preferences import SETTINGS


class PanelWidgets:
    def font(self, size="body", bold=False):
        return (FONT, TEXT[size], "bold" if bold else "normal")

    def label(self, parent, text="", size="body", muted=False, bold=False):
        return tk.Label(
            parent,
            text=text,
            font=self.font(size, bold),
            fg=self.muted if muted else self.ink,
            bg=parent.cget("bg"),
            anchor="w",
            justify="left",
        )

    def wrap_label(self, label):
        """Wrap to allocated width, including narrower settings/weather cards."""
        label.config(wraplength=600)

        def fit(event):
            width = max(
                1, event.width - 2 * label.winfo_pixels(str(label.cget("padx"))) - 8
            )
            if label.winfo_pixels(str(label.cget("wraplength"))) != width:
                label.config(wraplength=width)

        label.bind("<Configure>", fit)
        return label

    def text(self, parent, text="", size="body", muted=False, **pack):
        """A paragraph: wraps to the width it is given."""
        label = self.wrap_label(self.label(parent, text, size, muted))
        label.pack(fill="x", **pack)
        return label

    def note(self, parent, text="", **pack):
        """Small muted explanation under a control."""
        return self.text(parent, text, "small", True, pady=(GAP // 2, 0), **pack)

    def link_button(self, parent, text, icon, action):
        """A row that opens a page or topic: icon, words, and a chevron on the right."""
        button = self.button(parent, text + "  ›", action)
        button.config(image=self.icon(icon, self.icon_colour, 24), compound="left", anchor="w")
        return button

    def text_link(self, parent, text, action):
        """Words that open a page, without a box around them."""
        button = self.button(parent, text + "  ›", action)
        button.config(bg=parent.cget("bg"), highlightbackground=parent.cget("bg"), padx=0)
        return button

    def button(self, parent, text, action, accent=False, size="body"):
        """TOUCH tall in any font: the padding is whatever the text leaves over."""
        button = tk.Button(
            parent,
            text=text,
            command=action,
            font=self.font(size, accent),
            fg=self.ink,
            bg=self.control,
            activebackground=self.pressed_colour(),
            activeforeground=self.ink,
            disabledforeground=self.muted,
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.control,
            highlightcolor=self.control,
            padx=2 * GAP,
            pady=0,
            takefocus=True,
        )
        button.config(pady=max(0, (TOUCH - button.winfo_reqheight()) // 2))
        if accent:  # the one main action: LESA blue
            button.config(bg=self.accent, fg=self.selected_ink, activebackground=self.accent_pressed,
                          activeforeground=self.selected_ink, highlightbackground=self.accent,
                          highlightcolor=self.accent)
        button.bind("<ButtonPress-1>", lambda event: self.show_tip(text), add="+")
        button.bind("<FocusIn>", lambda event: button.config(
            highlightcolor=self.ink if self.keyboard_navigation else button.cget("bg")
        ), add="+")
        return button

    def show_tip(self, text):
        if (
            self.settings["hints"]
            and not self.pending
            and not self.release_target
            and not self.closing
            and self.light_state != "failed"
        ):
            tip = TIPS.get(text)
            if text in ("Fid", "Sat", "Dul"):
                tip = (
                    "Applies the room's "
                    + text
                    + " spectral scene to all lights. The name matches Legacy."
                )
            if tip:
                self.status_text.set(tip)

    def button_focus(self, keyboard):
        """Show a neutral focus outline for keyboard use, without a touch halo."""
        self.keyboard_navigation = keyboard
        if self.closed:
            return
        widget = self.root.focus_get()
        if isinstance(widget, tk.Button):
            widget.config(highlightcolor=self.ink if keyboard else widget.cget("bg"))

    def pressed_colour(self):
        return THEMES[self.theme or "light"]["pressed"]

    def value_row(self, parent, title="", size="body"):
        """A name on the left, its value on the right; a long value wraps. Returns (row, name, value)."""
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x")
        name, value = self.label(row, title, size), self.wrap_label(self.label(row, size=size))
        value.config(anchor="e", justify="right")
        name.pack(side="left", anchor="n", padx=(0, 2 * GAP))
        value.pack(side="left", fill="x", expand=True)
        return row, name, value

    def fixed(self, parent, width=0, height=0, bg=None, **pack):
        """A box that keeps its size whatever goes in it, so nothing around it moves.
        Packed straight away when given pack options."""
        box = tk.Frame(parent, bg=bg or parent.cget("bg"), width=width, height=height)
        box.pack_propagate(False)
        if pack:
            box.pack(**pack)
        return box

    def card(self, parent, bg=None):
        """A bordered panel: a scene, a step, a slider, a dialog. The caller places it."""
        return tk.Frame(parent, bg=bg or self.surface, highlightthickness=1, highlightbackground=self.border)

    def card_grid(self, parent, count, columns=2, below=0):
        """Equal-width cards read left to right, 10 px apart; `below` is the space under each."""
        grid = tk.Frame(parent, bg=parent.cget("bg"))
        grid.pack(fill="x")
        cards = []
        for index in range(count):
            row, column = divmod(index, columns)
            grid.columnconfigure(column, weight=1, uniform="cards")
            card = self.card(grid)
            card.grid(row=row, column=column, sticky="nsew", pady=(0, below),
                      padx=(0, 10) if column < columns - 1 else 0)
            cards.append(card)
        return cards

    def section(self, parent, title=None, right=None):
        """A titled group. `right` builds a widget for the header's right side."""
        frame = tk.Frame(parent, bg=parent.cget("bg"))
        frame.pack(fill="x", pady=(0, 2 * GAP))
        if title:
            header = tk.Frame(frame, bg=frame.cget("bg"))
            header.pack(fill="x", pady=(0, GAP))
            self.label(header, title, "heading").pack(side="left")
            if right:
                right(header).pack(side="right")
            frame.header = header
        return frame

    def selector(self, parent, labels, current, choose):
        """The one dropdown: current value shown, choices on touch."""
        value = tk.StringVar(master=self.root, value=current)
        menu = tk.OptionMenu(parent, value, *labels, command=choose)
        menu._value = value  # Tk keeps only a name; keep the variable alive with the menu
        menu.config(
            font=self.font(), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink,
            highlightthickness=0, bd=0, padx=2 * GAP, pady=12, width=220,
            image=self.icon("dropdown", self.ink, 24), compound="right", indicatoron=False,
        )
        menu["menu"].config(
            font=self.font("heading"), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink, activeborderwidth=6,
        )
        return menu

    def setting(self, parent, key):
        """A saved setting: name on the left, its current value on the right."""
        item = SETTINGS[key]
        frame = tk.Frame(parent, bg=parent.cget("bg"))
        frame.pack(fill="x", pady=(0, 2 * GAP))
        row = tk.Frame(frame, bg=frame.cget("bg"))
        row.pack(fill="x")
        self.label(row, item.title).pack(side="left")
        values = dict(item.choices)
        self.selector(row, list(values), next(label for label, value in item.choices if value == self.settings[key]),
                      lambda label: self.choose(key, values[label])).pack(side="right")
        if item.note:
            self.note(frame, item.note)

    def action_grid(self, parent, items, columns=2):
        """Buttons with a one-line note under each, read left to right, top to bottom."""
        grid = tk.Frame(parent, bg=parent.cget("bg"))
        grid.pack(fill="x")
        buttons = []
        for index, (text, action, note) in enumerate(items):
            row, column = divmod(index, columns)
            grid.columnconfigure(column, weight=1, uniform="actions")
            cell = tk.Frame(grid, bg=grid.cget("bg"))
            cell.grid(row=row, column=column, sticky="nsew", padx=(0 if column == 0 else GAP, 0), pady=(0, GAP))
            button = self.button(cell, text, action)
            button.pack(fill="x")
            self.note(cell, note)
            buttons.append(button)
        return buttons

    def row_buttons(self, parent, items, height=TOUCH, gap=GAP):
        row = tk.Frame(parent, bg=parent.cget("bg"), height=height)
        row.pack(fill="x", pady=(0, GAP))
        row.grid_propagate(False)
        row.rowconfigure(0, weight=1)
        buttons = []
        for index, (text, action, accent) in enumerate(items):
            button = self.button(row, text, action, accent)
            # Spacer columns keep the actual button widths equal, including the last.
            row.columnconfigure(index * 2, weight=1, uniform="buttons")
            if index:
                row.columnconfigure(index * 2 - 1, minsize=gap)
            button.grid(row=0, column=index * 2, sticky="nsew")
            buttons.append(button)
        return buttons

    def photo(self, key, image):
        if key not in self.icon_cache:
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            self.icon_cache[key] = tk.PhotoImage(
                data=base64.b64encode(buffer.getvalue()).decode("ascii")
            )
        return self.icon_cache[key]

    def icon(self, kind, colour, size=32):
        key = (kind, colour, size)
        if key not in self.icon_cache:
            self.photo(key, panel_icons.control(kind, colour, size))
        return self.icon_cache[key]

    def tick_box(self, ticked):
        """A clear 28 px checkbox drawn in the theme colours."""
        key = ("tick", ticked, self.ink, self.bg)
        if key not in self.icon_cache:
            from PIL import Image, ImageDraw
            image = Image.new("RGBA", (28, 28), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((1, 1, 26, 26), 5, outline=self.ink, width=2,
                                   fill=self.ink if ticked else None)
            if ticked:
                draw.line((7, 14, 12, 19, 21, 8), fill=self.bg, width=3, joint="curve")
            self.photo(key, image)
        return self.icon_cache[key]

    def confirmation_dialog(self, title, text, action, on_confirm, check=None):
        """Every confirmation looks the same: the page is covered, one card says what will
        happen, then Cancel and the action. With `check`, the action waits for a tick.
        on_confirm(close, say) runs the action; say(text) shows a problem in the card."""
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry("1280x800+0+0")
        dialog.overrideredirect(True)
        dialog.configure(bg=self.surface)
        dialog.transient(self.root)
        dialog.grab_set()
        card = self.card(dialog, self.bg)
        card.place(relx=0.5, rely=0.5, anchor="center", width=720)
        content = tk.Frame(card, bg=self.bg)
        content.pack(fill="both", padx=4 * GAP, pady=4 * GAP)
        self.label(content, title, "title").pack(anchor="w", pady=(0, 2 * GAP))
        self.text(content, text)
        ticked = tk.BooleanVar(master=self.root, value=check is None)

        def close():
            dialog.grab_release()
            dialog.destroy()

        def confirm():
            if ticked.get():
                on_confirm(close, lambda message: problem.config(text=message))

        def tick():
            ticked.set(not ticked.get())
            box.config(image=self.tick_box(ticked.get()))
            self.main_action_ready(buttons[1], ticked.get())

        if check:
            box = self.button(content, "  " + check, tick)
            box.config(anchor="w", image=self.tick_box(False), compound="left")
            box.pack(fill="x", pady=(3 * GAP, 0))
        row = tk.Frame(content, bg=self.bg)
        row.pack(fill="x", pady=(3 * GAP, 0))
        buttons = self.row_buttons(row, [("Cancel", close, False), (action, confirm, True)])
        problem = self.label(content, size="small")  # under the buttons: never moves them
        problem.config(fg=self.warning)
        problem.pack(fill="x", pady=(GAP, 0))
        if check:
            self.main_action_ready(buttons[1], False)
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog._buttons = buttons
        return dialog

    def main_action_ready(self, button, ready):
        """A main action waiting for a tick looks like an ordinary disabled button."""
        colour = self.accent if ready else self.control
        button.config(state="normal" if ready else "disabled", bg=colour,
                      highlightbackground=colour, highlightcolor=colour)
