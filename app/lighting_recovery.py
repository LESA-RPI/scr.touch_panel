"""Who has the lights, kept on the card so that a power cut or a crash cannot make the panel forget.

Everyday light commands stay in memory and never wait for the card. Legacy, restarts and blind movements
are noted first; without the note they do not start.
"""

import json
import os
from time import monotonic

from preferences import Saver

CARD_TROUBLE = "This panel's memory card cannot save. The lights still work. Ask at the CSCMS Suite (CII 7015)."
SAVE_WITHIN_S = 10  # a card that takes longer counts as failed


class LightingRecovery:
    """Called only by the panel owner."""

    STATUSES = ("normal", "uncertain", "legacy")

    def __init__(self, path=None):
        self.path, self.saver = os.fspath(path) if path else None, None
        self.saving_since, self.request_id, self.returning = 0, None, False
        self.state = {"status": "normal", "restart_pending": False, "blinds_blocked": False}
        if self.path is None:
            return
        self.saver = Saver(self.path)
        try:
            with open(self.path, encoding="utf-8") as stream:
                saved = json.load(stream)
            saved = {key: saved[key] for key in self.state}
            if saved["status"] not in self.STATUSES or {type(saved["restart_pending"]), type(saved["blinds_blocked"])} != {bool}:
                raise ValueError("Invalid lighting recovery state")
            self.state = saved
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            self.saver.error = str(error) or "Lighting recovery state could not be read"
            self.state["status"] = "uncertain"  # Legacy may have had the lights: a check comes first

    @property
    def pending(self):
        """A note is on its way to the card."""
        return bool(self.saver and not self.saver.settled.is_set() and monotonic() - self.saving_since <= SAVE_WITHIN_S)

    @property
    def error(self):
        """Why the last note is not on the card, or None."""
        if not self.saver or self.pending:
            return None
        return self.saver.error if self.saver.settled.is_set() else "The memory card did not answer in time"

    @property
    def restart_pending(self):
        return self.state["restart_pending"]

    def _save(self, **changes):
        self.state = dict(self.state, **changes)
        if self.saver:
            if self.saver.settled.is_set():
                self.saving_since = monotonic()
            self.saver.save(self.state)

    def need_card(self):
        if self.error:
            raise RuntimeError(CARD_TROUBLE)

    def begin_write(self, request_id, returning=False, blind=False):
        if blind:
            self.need_card()
        if (self.state["status"] != "normal" or self.restart_pending) and not returning:
            raise RuntimeError("The lights need a check first. Press Check connection.")
        if self.request_id:
            raise RuntimeError("A lighting command is already pending")
        if blind and self.state["blinds_blocked"]:
            raise RuntimeError("Blind movement must be checked first")
        self.returning = returning
        if returning:
            self.mark_uncertain()
        elif blind:
            self._save(blinds_blocked=True)
        self.request_id = request_id

    def finish_write(self, request_id):
        if request_id != self.request_id:
            raise ValueError("Lighting command result does not match")
        if self.returning:
            self._save(status="normal", restart_pending=False)
        self.request_id = None

    def clear_blind_block(self):
        if self.state["blinds_blocked"]:
            self._save(blinds_blocked=False)

    def mark_uncertain(self):
        self.request_id = None
        self._save(status="uncertain")

    def retry(self):
        """Try the card again."""
        self._save()

    def enter_legacy(self):
        if (self.restart_pending or self.state["status"] not in ("normal", "uncertain")
                or self.request_id):
            raise RuntimeError("The lights need a check before opening Legacy. Press Check connection.")
        self.need_card()
        self._save(status="legacy")

    def begin_restart(self):
        self.need_card()
        self._save(restart_pending=True)

    def finish_restart_check(self):
        self._save(restart_pending=False)

    def public(self):
        status = "uncertain" if self.restart_pending else self.state["status"]
        if self.request_id:
            status = "returning" if self.returning else "writing"
        title, detail = {
            "normal": ("Lighting ready", "Current lighting is preserved."),
            "writing": ("Changing the lights", "Waiting for the lights to confirm."),
            "uncertain": ("The lights need a check", "Press Check connection to read the lights again. Light levels stay as they are."),
            "returning": ("Checking the lights", "Stopping Sun/Circ and checking current settings. Light levels are kept."),
            "legacy": ("Legacy is open", "The original room app controls the lights. Return Home to use Beta."),
        }[status]
        return {"status": status, "title": title, "detail": detail, "can_check": status in ("normal", "uncertain", "legacy")}
