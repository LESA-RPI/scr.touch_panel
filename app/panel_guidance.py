"""Terminal commands to read, and how this Pi and the room are doing."""

from time import monotonic
from command_reference import command_tokens
import sys
import tkinter as tk


class PanelGuidance:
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

    def refresh_resources(self):
        """Memory, disk, temperature and power supply of this Pi: often while someone looks, otherwise now and then."""
        answer = self.resources.take()
        if answer:
            self.health_cache = answer[0] or {"error": answer[1]}
        if monotonic() - self.health_at >= (5 if self.showing("settings/system") else 60):
            self.health_at = monotonic()
            self.resources.start()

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
