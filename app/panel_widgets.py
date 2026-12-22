"""The building blocks every page is made of: text, buttons, cards, rows, dialogs."""

import base64
import panel_icons
import tkinter as tk
from design_tokens import THEMES
from io import BytesIO
from panel_common import FONT, GAP, TEXT, TOUCH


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
            bd=0,
            padx=0,
            pady=0,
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

    def button(self, parent, text, action, accent=False, size="body"):
        """TOUCH tall in any font: the padding is whatever the text leaves over."""
        button = tk.Button(
            parent,
            text=text,
            command=action,
            font=self.font(size, accent),
            fg=self.ink,
            bg=self.bg,  # Tk hatches the picture of a grey button in its first colour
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
        button.config(bg=self.control, pady=max(0, (TOUCH - button.winfo_reqheight()) // 2))
        if accent:  # the one main action: LESA blue
            button.config(bg=self.accent, fg=self.selected_ink, activebackground=self.accent_pressed,
                          activeforeground=self.selected_ink, highlightbackground=self.accent,
                          highlightcolor=self.accent)
        button.bind("<FocusIn>", lambda event: button.config(
            highlightcolor=self.ink if self.keyboard_navigation else button.cget("bg")
        ), add="+")
        return button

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

    def fixed(self, parent, width=0, height=0, bg=None, **pack):
        """A box that keeps its size whatever goes in it, so nothing around it moves.
        Packed straight away when given pack options."""
        box = tk.Frame(parent, bg=bg or parent.cget("bg"), width=width, height=height)
        box.pack_propagate(False)
        if pack:
            box.pack(**pack)
        return box

    def card(self, parent, bg=None):
        """The box a part of a page sits in. The caller places it."""
        return tk.Frame(parent, bg=bg or self.surface)

    def selector(self, parent, labels, current, choose):
        """The one dropdown: current value shown, choices on touch."""
        value = tk.StringVar(master=self.root, value=current)
        menu = tk.OptionMenu(parent, value, *labels, command=choose)
        menu._value = value  # Tk keeps only a name; keep the variable alive with the menu
        menu.config(
            font=self.font(), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink,
            highlightthickness=0, bd=0, padx=2 * GAP, pady=12, width=170,
            image=self.icon("dropdown", self.ink, 24), compound="right", indicatoron=False,
        )
        menu["menu"].config(
            font=self.font("heading"), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink, activeborderwidth=6,
        )
        return menu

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

    def drawn(self, key, size, draw):
        """A small smooth shape: drawn four times as large, then made smaller."""
        if key not in self.icon_cache:
            from PIL import Image, ImageDraw
            image = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
            draw(ImageDraw.Draw(image))
            self.photo(key, image.resize((size, size), Image.Resampling.LANCZOS))
        return self.icon_cache[key]

    def tick_box(self, ticked):
        """A clear 28 px checkbox in the theme colours."""
        ink, paper = self.ink, self.surface

        def draw(on):
            on.rounded_rectangle((4, 4, 106, 106), 20, outline=ink, width=8, fill=ink if ticked else None)
            if ticked:
                on.line((28, 56, 48, 76, 84, 32), fill=paper, width=12, joint="curve")
        return self.drawn(("tick", ticked, ink, paper), 28, draw)

    def dot(self, colour):
        return self.drawn(("dot", colour), 14, lambda on: on.ellipse((2, 2, 53, 53), fill=colour))

    def slider_thumb(self, state):
        edge, fill = {"off": (self.border, self.bg), "pressed": (self.accent, self.accent),
                      "focus": (self.accent, self.ink)}.get(state, (self.accent, self.surface if self.theme == "light" else self.ink))
        return self.drawn(("thumb", edge, fill), 40, lambda on: on.ellipse((3, 3, 156, 156), fill=fill, outline=edge, width=13))

    def confirmation_dialog(self, title, text, action, on_confirm, check=None):
        """Every confirmation looks the same: the page is covered, one card says what will
        happen, then Cancel and the action. With `check`, the action waits for a tick.
        on_confirm(close, say) runs the action; say(text) shows a problem in the card."""
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry("1280x800+0+0")
        dialog.overrideredirect(True)
        dialog.configure(bg=self.bg)
        dialog.transient(self.root)
        dialog.grab_set()
        card = self.card(dialog)
        card.place(relx=0.5, rely=0.5, anchor="center", width=720)
        content = tk.Frame(card, bg=self.surface)
        content.pack(fill="both", padx=4 * GAP, pady=4 * GAP)
        self.label(content, title, "title").pack(anchor="w", pady=(0, 2 * GAP))
        self.text(content, text)
        ticked = tk.BooleanVar(master=self.root, value=not check)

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
        row = tk.Frame(content, bg=self.surface)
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
