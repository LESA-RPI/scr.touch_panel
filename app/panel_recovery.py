"""Ownership and read-first recovery on the existing panel event loop."""

from pathlib import Path
import os
import signal
import subprocess
import time
import tkinter as tk
from time import localtime, monotonic

from lighting_recovery import LightingRecovery
from preferences import sync_directory
from room_actions import COMPUTER_BACK_S, RESTART_NAMES, RESTART_NOTES, RESTARTS
from panel_common import GAP, WRITES, alive, enabled, update
from scr_touch_panel_lights import PRESETS


BLINDS_UNCONFIRMED = "Blinds may not have finished moving. Check them, then press Check connection."
# Room services leak memory; restart them weekly in the quiet hour when nobody is using the panel.
STUCK = "Still stuck? Open Legacy, the original app, or ask at the CSCMS Suite (CII 7015)."
RESTART_HINT = " If that does not help, use Restart lights in Settings → System."
SERVICES_RETRY_S = 1800  # after a power cut the room software is started again at most this often
AUTO_RESTART_DAYS, AUTO_RESTART_HOUR, AUTO_RESTART_IDLE_S = 7, 4, 2 * 3600
# How the room is, in a word: (label, icon, tone). The panel's badge and the website's chip show this.
CHECKING, CHECK_NEEDED = ("Checking", "clock", "busy"), ("Check needed", "link-off", "warning")
STATUS = {
    "ready": ("Ready", "link-ok", "good"),
    "applying": ("Sending", "clock", "busy"),
    "connecting": CHECKING, "checking": CHECKING, "returning": CHECKING,
    "restarting": ("Restarting", "clock", "busy"),
    "failed": CHECK_NEEDED, "uncertain": CHECK_NEEDED,
    "disconnected": ("Offline", "link-off", "off"),
    "legacy": ("Legacy", "original", "off"),
    "preview": ("Preview", "link-off", "off"),
}
STATUS_DETAIL = {"ready": "The lights are ready to use.", "applying": "Waiting for the lights to confirm."}
# System's ladder of fixes, gentlest first: (button, what happens).
FIXES = [
    ("Check connection", "Light levels stay."),
    ("Restart lights", "Lights stay on. 30 s."),
    ("Restart room services", "All room software. 2 min."),
    ("Power-cycle lights", "Dark for about 1 min."),
    ("Restart panel", "This screen. 1 min."),
    ("Shut down panel", "Before unplugging it."),
]


class PanelRecovery:
    services_retry_at = 0
    restart_verb = "restart-lights"  # the room action of the current or last restart

    def init_recovery(self):
        path = self.args.lighting_state
        if self.args.live_lights and not path:  # any connected launch: uncertainty must survive a restart
            socket = self.args.control_socket
            path = (socket + ".lighting.json") if socket else str(Path.home() / ".cache/scr-panel/lighting-ownership.json")
        self.recovery = LightingRecovery(path, background=True)

    def startup_lighting(self):
        if not self.args.live_lights:
            return
        self.legacy_previous_pid = self.previous_legacy_pid()
        if self.recovery.state["status"] == "legacy" or self.legacy_previous_pid is not None:
            self.stop_legacy()
        elif not self.ownership_blocked():
            self.start_worker()

    def command_lost(self, reason):
        recovery = self.recovery
        if recovery.error:
            return
        if self.legacy_returning:
            self.legacy_returning = False
            recovery.mark_uncertain(reason)
        elif recovery.request_id:
            recovery.finish_write(recovery.request_id)
            self.reconnect_after_exit = True

    def reconnect_when_due(self):
        """After an outage the lights come back by themselves: read them again after 1, 2, 4… 10 minutes.
        It only reads. An uncertain change or an open Legacy still waits for a person."""
        if self.light_state != "failed" or self.recovery.state["status"] != "normal" or self.recovery.error:
            self.reconnect_at = None
            if self.light_state == "ready":
                self.reconnect_wait = 60
        elif self.reconnect_at is None:
            self.reconnect_at = monotonic() + self.reconnect_wait
        elif monotonic() >= self.reconnect_at and self.recovery_snapshot()["can_check"]:
            self.reconnect_at, self.reconnect_wait = None, min(600, self.reconnect_wait * 2)
            self.check_connection(acknowledge_blinds=False)

    def ownership_blocked(self):
        recovery = self.recovery
        # The current write may finish, but no new actuator may start while it is pending.
        return bool(self.restart_interlock() or recovery.error or recovery.pending
                    or recovery.state["status"] != "normal")

    def legacy_active(self):
        """Legacy is running or still being closed: Beta must not touch the lights."""
        return self.legacy_stopping_at is not None or self.legacy_alive()

    def handoff_busy(self):
        """A controller handoff, close or power action is under way: stay on this page."""
        return bool(self.release_target or self.closing or self.power_busy()
                    or self.legacy_stopping_at is not None)

    def light_busy(self):
        """Anything that must finish before a new light action starts."""
        return bool(self.pending or self.queued_intent or self.handoff_busy())

    def dialog_open(self):
        """A question or a list waits for a touch: redrawing the page now would close it."""
        return self.root is not None and bool(self.root.tk.call("grab", "current"))

    def restart_in_progress(self):
        return (self.restart_save_started is not None or self.computer_back_by is not None
                or self.room_actions.running in RESTARTS)

    def restart_interlock(self):
        if self.restart_in_progress():
            return "Wait for the restart to finish."
        if self.recovery.restart_pending:
            return "Run Check connection before continuing."
        return None

    def legacy_entry_blocker(self):
        if os.environ.get("SCR_FAKE_ROOM") == "1":
            return "Legacy talks to the real room, so it is not available in the pretend room."
        restart = self.restart_interlock()
        if restart:
            return restart
        recovery = self.recovery
        if recovery.error or recovery.pending:
            return self.recovery_snapshot()["detail"]
        if (self.light_state == "failed" and self.light_changes_requested
                and recovery.state["status"] == "normal"):
            return "The lights did not confirm the last change. Press Check connection first."
        return None

    def recovery_snapshot(self, ignore_touch=False):
        recovery = self.recovery
        result = recovery.public()
        if self.page == "legacy":
            result.update(status="legacy", title="Legacy is open", detail="The original room app controls the lights. Return Home to use Beta.", can_check=False, write_blocked=True)
        elif self.recovery.pending and not self.recovery.error:
            result.update(status="writing", title="Getting ready", detail="The buttons come back in a moment.", can_check=False, write_blocked=True)
        elif self.legacy_returning:
            result.update(status="returning", title="Coming back from Legacy", detail="Stopping Sun/Circ and checking current settings. Light levels are kept.", can_check=False, write_blocked=True)
        elif self.light_state == "connecting" and not self.ownership_blocked():
            result.update(status="checking", title="Checking the lights", detail="Reading the lights. Light levels stay as they are.", can_check=False)
        elif result["status"] == "normal" and self.light_state not in ("ready", "applying"):
            result.update(status="offline", title="The lights are not connected", detail="Press Check connection to read them again. Light levels stay as they are.")
        if self.pending and self.pending.get("action") == "check":
            result.update(status="checking", title="Checking the lights", detail="Reading the lights. Light levels stay as they are.", can_check=False)
        actions = self.room_actions
        if self.restart_in_progress():
            title = {"restart-services": "Restarting room services",
                     "restart-computer": "Restarting the room computer",
                     "power-cycle-lights": "Power-cycling lights"}.get(self.restart_verb, "Restarting lights")
            result.update(status="restarting", title=title,
                          detail=(actions.progress if actions.running in RESTARTS else
                                  "Waiting for the room computer to come back." if self.computer_back_by else
                                  "Getting ready.") or "Working on the room computer.",
                          can_check=False, write_blocked=True)
        problem = self.light_problem
        if problem and result["status"] in ("uncertain", "offline"):
            # Say which light is out before asking for another check.
            result["detail"] = problem + " " + result["detail"]
        if (result["status"] in ("uncertain", "offline") and not recovery.restart_pending and actions is not None
                and actions.configured and self.args.live_lights):
            result["detail"] += RESTART_HINT
        result["can_check"] = bool(result["can_check"] and self.args.live_lights and not self.light_busy()
                                  and (ignore_touch or not self.press_active) and self.page != "legacy"
                                  and not self.legacy_active())
        if self.worker and (not self.worker_ready or self.worker.stdin.closed or self.worker.poll() is not None):
            result["can_check"] = False
        return result

    def room_status(self):
        """One answer to "how is the room?" for both front ends."""
        recovery = self.recovery_snapshot(ignore_touch=True)
        key = recovery["status"] if recovery["status"] in STATUS else self.light_state
        if not self.args.live_lights:
            key = "preview"
        label, icon, tone = STATUS[key]
        return {"key": key, "label": label, "icon": icon, "tone": tone,
                "detail": STATUS_DETAIL.get(key) or recovery["detail"]}

    def recovery_contents(self, parent):
        card = tk.Frame(parent, bg=self.bg)
        card.pack(fill="x", pady=(GAP, 0))
        # System always shows its three fixes in one equal row; elsewhere only what helps now.
        card._system = self.page == "system"
        actions = [self.check_connection_after_release, self.restart_lights_pressed,
                   lambda: self.restart_lights_pressed("restart-services"),
                   lambda: self.restart_lights_pressed("power-cycle-lights"),
                   lambda: self.confirm_power("reboot"), lambda: self.confirm_power("shutdown")]
        self.services_button = self.power_cycle_button = None
        if card._system:
            buttons = self.action_grid(card, [(text, action, note) for (text, note), action in zip(FIXES, actions)], 3)
            self.recovery_button, self.restart_button, self.services_button, self.power_cycle_button = buttons[:4]
            self.power_buttons = [(buttons[4], "reboot"), (buttons[5], "shutdown")]
            stuck = tk.Frame(card, bg=self.bg)
            stuck.pack(fill="x", pady=(GAP, 0))
            self.legacy_button = self.button(stuck, "Legacy", lambda: self.show("legacy"))
            self.legacy_button.pack(side="right")
            # A problem takes over this line, under the buttons, so no touch target ever moves.
            self.recovery_label = self.text(stuck, STUCK, "small", side="left", expand=True, padx=(0, 2 * GAP))
        else:
            row = tk.Frame(card, bg=self.bg)
            row.pack(anchor="w", pady=(0, GAP))
            self.recovery_button, self.restart_button = [
                self.button(row, text, action) for (text, _), action in zip(FIXES[:2], actions)]
            # Buttons above the explanation: changing text never moves a touch target.
            self.recovery_label = self.text(card, size="small")
        self.recovery_label._card = card
        self.update_recovery_view()

    def update_recovery_view(self):
        label = self.recovery_label
        if not alive(label):
            return
        # Keep the button in place during its own press; dispatch still checks
        # normal readiness after Tk's global release handler clears the touch.
        state = self.recovery_snapshot(ignore_touch=True)
        status = state["status"]
        card = label._card
        button, restart = self.recovery_button, self.restart_button
        show_restart = self.restart_lights_available(state) or (
            card._system and self.room_actions.configured and self.args.live_lights
        )
        blocker = self.restart_lights_blocker() if show_restart else None
        detail = state.get("detail", "")
        if card._system and status == "normal":
            text = ""
        elif status == "returning" and not card._system:
            text = "Reading current settings before everyday controls return."
        else:
            text = detail.replace(RESTART_HINT, "")  # the button is on this page
        problem = self.light_problem
        if problem and status in ("normal", "writing") and problem not in text:
            text = problem
        if blocker and not self.restart_interlock():
            text += " " + blocker
        blind_blocked = not card._system and self.blind_state()["blocked"]
        if blind_blocked:
            text = BLINDS_UNCONFIRMED if status == "normal" else text + " " + BLINDS_UNCONFIRMED
        update(label, text=text or (STUCK if card._system else ""))
        show_card = card._system or show_restart or blind_blocked or (
            self.args.live_lights and status not in ("normal", "writing")
        )
        if show_card and not card.winfo_manager():
            card.pack(fill="x", pady=(GAP, 0))
        elif not show_card and card.winfo_manager():
            card.pack_forget()

        checking = status == "checking"
        update(button, text="Checking…" if checking else "Check connection", state=enabled(state["can_check"]))
        if card._system:  # fixed row: only text and state change
            for verb, widget in (("restart-lights", restart), ("restart-services", self.services_button),
                                 ("power-cycle-lights", self.power_cycle_button)):
                busy = status == "restarting" and self.restart_verb == verb
                update(widget, text="Restarting…" if busy else RESTART_NAMES[verb],
                       state=enabled(show_restart and not blocker))
            return
        if state["can_check"] or checking:
            if not button.winfo_manager():
                if restart.winfo_manager():
                    button.pack(side="left", before=restart)
                else:
                    button.pack(side="left")
        elif button.winfo_manager():
            button.pack_forget()
        if show_restart:
            update(restart, text="Restarting…" if status == "restarting" else "Restart lights",
                   state=enabled(not blocker))
            if not restart.winfo_manager():
                restart.pack(side="left", padx=(GAP, 0))
        elif restart.winfo_manager():
            restart.pack_forget()

    # ---------- Restart lights (room computer action) ----------

    def restart_lights_available(self, state=None):
        actions = self.room_actions
        if not (actions and actions.configured and self.args.live_lights):
            return False
        state = state or self.recovery_snapshot(ignore_touch=True)
        return bool(self.light_problem or state["status"] in ("uncertain", "offline", "restarting"))

    def restart_lights_blocker(self):
        interlock = self.restart_interlock()
        if interlock:
            return interlock
        actions = self.room_actions
        if not (actions and actions.configured and self.args.live_lights):
            return "Restart lights is unavailable."
        if actions.running:
            return "The room computer is busy. Try again in a moment."
        if self.recovery.error or self.recovery.pending:
            return "Wait for lighting recovery to finish saving or ask at the CSCMS Suite (CII 7015)."
        if self.page == "legacy" or self.legacy_active():
            return "Close Legacy first."
        if self.programme in ("Sun", "Circ"):
            return "Press Stop on Sun/Circ first."
        if self.light_busy():
            return "Wait for the current light change to finish."
        if self.light_state == "connecting":
            return "Wait for the lighting connection check to finish."
        return None

    def restart_lights_pressed(self, verb="restart-lights"):
        blocker = self.restart_lights_blocker()
        if blocker:
            self.lighting_feedback(blocker)
            self.refresh_room_views()
            return
        if self.dialog_open():
            return
        name = RESTART_NAMES[verb]
        self.confirmation_dialog(name + "?", RESTART_NOTES[verb], name,
                                 lambda close, say: (close(), self.confirm_restart_lights(verb)),
                                 "I have stopped any recording or experiment" if verb == "restart-computer" else None)

    def confirm_restart_lights(self, verb="restart-lights"):
        blocker = self.restart_lights_blocker()
        if blocker:
            self.lighting_feedback(blocker)
            self.refresh_room_views()
            return
        # Remember what the room showed, so it can be put back afterwards.
        self.restore_after_restart = None
        if self.confirmed_power != "off" and self.confirmed_scene != "Off":
            if self.confirmed_scene:
                self.restore_after_restart = ("preset", self.confirmed_scene)
            elif self.confirmed_intent:
                self.restore_after_restart = ("apply", self.confirmed_intent)
        self.restart_light_revision = self.light_command_revision
        self.restart_verb = verb
        self.cancel_intent()
        try:
            self.recovery.begin_restart()
        except RuntimeError:
            self.restore_after_restart = None
            self.lighting_feedback("The panel could not prepare the restart. Ask at the CSCMS Suite (CII 7015).")
            self.update_light_buttons()
            return
        self.light_state = "failed"
        self.restart_save_started = monotonic()
        self.start_saved_restart()
        self.update_light_buttons()
        self.refresh_room_views()

    def start_saved_restart(self):
        recovery = self.recovery
        if recovery.pending and monotonic() - self.restart_save_started <= 10:
            return
        self.restart_save_started = None
        if recovery.error or recovery.pending or self.closing:
            self.restore_after_restart = None
            self.lighting_feedback("The panel could not prepare the restart in time. Press Check connection or ask at the CSCMS Suite (CII 7015).")
        elif self.room_actions.start(self.restart_verb):
            self.emit("room_action", verb=self.restart_verb)
        else:
            self.restore_after_restart = None
            self.lighting_feedback("The room computer could not be reached. Press Check connection.")
        self.update_light_buttons()

    def poll_room_actions(self):
        actions = self.room_actions
        if actions is None:
            return
        status_started = False
        if self.restart_save_started is not None:
            self.start_saved_restart()
        elif self.computer_back_by is not None:
            self.services_after_computer()
        elif self.room_software_missing() and monotonic() >= self.services_retry_at:
            self.services_retry_at = monotonic() + SERVICES_RETRY_S
            self.programme = None  # whatever ran before stopped with the computer
            if not self.restart_lights_blocker():
                self.emit("auto_restart", reason="room computer started")
                self.confirm_restart_lights("restart-services")
        elif self.auto_restart_due():
            self.auto_restart_day = localtime().tm_yday  # one try a night, whatever the outcome
            self.emit("auto_restart", age_days=actions.status.get("services_age_days"))
            self.confirm_restart_lights("restart-services")
        elif actions.due() and self.page != "legacy":
            status_started = actions.start("status")
        before = actions.progress
        result = actions.poll()
        if result is None:
            if status_started or actions.progress != before or self.page == "system":
                self.refresh_room_views()
            return
        if result["verb"] == "status":
            self.power_reading(result)
            self.note_faults()
        else:
            self.emit("room_action_result", result=result)
            actions.status_at = actions.status_at and actions.status_at - 3600  # look again soon
        if result["verb"] in RESTARTS:
            outcome = result.get("result")
            if outcome == "refused":
                self.restore_after_restart = None  # nothing was changed, so nothing to put back
            if result["verb"] == "restart-computer" and outcome == "done":
                self.computer_back_by = monotonic() + COMPUTER_BACK_S
                actions.status, actions.status_at = None, actions.clock()  # what it said before no longer counts
                self.lighting_feedback("The room computer is restarting. Controls come back by themselves.")
            elif outcome in ("done", "partial", "refused"):
                self.lighting_feedback(result.get("detail", "Lights restarted.") + " Checking the lights.")
                if self.recovery_snapshot(ignore_touch=True)["can_check"]:
                    self.restore_until = monotonic() + 120
                    try:
                        self.check_connection(ignore_touch=True, acknowledge_blinds=False)
                    except RuntimeError:
                        self.restore_after_restart = None
                    if self.worker is None:
                        self.restore_after_restart = None
                else:
                    self.restore_after_restart = None
            else:
                self.restore_after_restart = None
                detail = result.get("detail") or "Lights could not be restarted."
                self.lighting_feedback(detail + " Press Check connection before using room controls.")
            self.update_light_buttons()
        self.refresh_room_views()

    def room_software_missing(self):
        """The room computer came up today (a power cut, a restart) and, as always, started nothing by itself."""
        actions = self.room_actions
        status = actions.status or {}
        return bool(actions.reachable and actions.running is None and not self.legacy_active() and self.page != "legacy"
                    and status.get("uptime_days") == 0 and status.get("ros_master") is False)

    def services_after_computer(self):
        """A restart asked for here: wait for the room computer, then start the room services."""
        actions = self.room_actions
        if monotonic() > self.computer_back_by:
            self.computer_back_by = self.restore_after_restart = None
            self.lighting_feedback("The room computer did not come back. Ask at the CSCMS Suite (CII 7015).")
            self.update_light_buttons()
        elif self.room_software_missing():
            self.computer_back_by, self.restart_verb = None, "restart-services"
            actions.start("restart-services")
        elif actions.running is None and actions.clock() - actions.status_at > 40:
            actions.start("status")

    def auto_restart_due(self):
        age = (self.room_actions.status or {}).get("services_age_days")
        return (self.settings["weekly_restart"] and isinstance(age, int) and age >= AUTO_RESTART_DAYS and self.room_actions.reachable is True
                and localtime().tm_hour == AUTO_RESTART_HOUR
                and self.auto_restart_day != localtime().tm_yday
                and monotonic() - self.last_touch >= AUTO_RESTART_IDLE_S
                and not self.restart_lights_blocker())

    def refresh_room_views(self):
        self.update_recovery_view()
        self.update_power_page()
        rows = self.diagnostics_rows
        if self.page == "system" and rows is not None:
            try:
                if rows.winfo_exists() and rows.winfo_ismapped():
                    self.update_room_diagnostics()
            except tk.TclError:
                pass

    def restore_scene_after_restart(self, restore, revision, deadline):
        if (self.light_state != "ready" or self.ownership_blocked()
                or self.light_busy() or self.page in ("legacy", "blank") or monotonic() > deadline
                or self.light_command_revision != revision):
            return
        kind, value = restore
        if kind == "preset" and (value in PRESETS or value == "Gradient"):
            self.preset(value)
        elif kind == "apply" and value:
            action, arguments = value
            self.apply(action, immediate=True, **arguments)

    def check_connection_after_release(self):
        def check_if_available():
            if self.recovery_snapshot()["can_check"]:
                self.check_connection()

        self.root.after_idle(check_if_available)

    def check_connection(self, ignore_touch=False, acknowledge_blinds=True):
        if not self.recovery_snapshot(ignore_touch=ignore_touch)["can_check"]:
            raise RuntimeError("Wait for the current action, or ask at the CSCMS Suite (CII 7015).")
        self.cancel_intent()
        action = None
        if self.recovery.error:
            self.recovery.retry()
        if self.recovery.state["status"] != "normal":
            self.legacy_returning = True
            if self.worker:
                # return_legacy needs a fresh helper, never an already acquired one.
                self.release_target = "check_connection"
                action = "release"
            else:
                self.start_worker(legacy_return=True)
        elif self.worker:
            action = "check"
        else:
            if self.recovery.restart_pending:
                self.start_worker(check_restart=True)
            else:
                self.start_worker()
        if acknowledge_blinds:
            self.recovery.clear_blind_block()
        if action and not self.request(action):
            if action == "release":
                self.release_target = None
                self.legacy_returning = False
            raise RuntimeError("The lighting connection could not be checked.")
        self.update_light_buttons()

    def legacy_paths(self):
        cache = Path.home() / ".cache/scr-panel"
        return cache / "original.pid", cache / "original.log"

    def previous_legacy_pid(self):
        """Trust only our PID file and the exact wrapper/classic-dir arguments."""
        try:
            pid = int(self.legacy_paths()[0].read_text().strip())
            if pid <= 1:
                return None
            args = Path("/proc", str(pid), "cmdline").read_bytes().split(b"\0")
            decoded = [os.fsdecode(arg) for arg in args if arg]
            directory = str(Path(self.args.classic_dir).resolve())
            index = decoded.index("--classic-dir")
            if (any(arg.endswith("/run_original.py") for arg in decoded)
                    and decoded[index + 1] == directory):
                return pid
        except (OSError, ValueError, IndexError):
            pass
        return None

    def legacy_alive(self):
        process = self.legacy_process
        if process is not None:
            return process.poll() is None
        pid = self.legacy_previous_pid
        return pid is not None and self.previous_legacy_pid() == pid

    def start_legacy(self):
        if self.worker is not None:
            raise RuntimeError("The lighting helper must exit before Legacy starts")
        if self.legacy_process is not None:
            return True
        pid_path, log_path = self.legacy_paths()
        try:
            pid_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory = str(Path(self.args.classic_dir).resolve())
            command = [self.args.classic_python, "-u", "-B",
                       str(Path(__file__).with_name("run_original.py").resolve()),
                       "--classic-dir", directory]
            with log_path.open("ab") as log:
                self.legacy_process = subprocess.Popen(command, cwd=directory, stdout=log,
                                                       stderr=subprocess.STDOUT, close_fds=True,
                                                       start_new_session=True)
            with pid_path.open("w") as stream:
                stream.write(str(self.legacy_process.pid) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            sync_directory(pid_path.parent)
            return True
        except OSError:
            if self.legacy_process is not None:
                self.stop_legacy()
            else:
                self.recovery.mark_uncertain("Legacy could not start. Press Check connection.")
            self.status_text.set("Legacy could not start. Press Check connection.")
            return False

    def signal_legacy(self, signum):
        process = self.legacy_process
        pid = process.pid if process is not None else self.legacy_previous_pid
        if pid is not None:
            try:
                os.killpg(pid, signum)
            except ProcessLookupError:
                # The retired boot launcher did not give Legacy its own group.
                # Its validated PID may still be present during the first upgrade.
                if process is None and self.previous_legacy_pid() == pid:
                    try:
                        os.kill(pid, signum)
                    except ProcessLookupError:
                        pass

    def stop_legacy(self):
        """Poll the child exit without blocking Tk; never acquire alongside Legacy."""
        if self.legacy_stopping_at is not None:
            return
        self.legacy_stopping_at = time.monotonic()
        self.legacy_killed = False
        self.signal_legacy(signal.SIGTERM)
        self.status_text.set("Closing Legacy…")

    def poll_legacy(self):
        process = self.legacy_process
        if self.legacy_stopping_at is None:
            if process is not None and process.poll() is not None:
                self.stop_legacy()  # Window close and crash use exactly the Home path.
            else:
                return
        if self.legacy_alive():
            if not self.legacy_killed and time.monotonic() - self.legacy_stopping_at >= 3:
                self.signal_legacy(signal.SIGKILL)
                self.legacy_killed = True
            return
        # Also remove any remaining members after the leader exits.
        if not self.legacy_killed:
            self.signal_legacy(signal.SIGKILL)
        if process is not None:
            process.wait()  # poll already proved exit; reap without waiting on Tk.
        self.legacy_process = self.legacy_previous_pid = None
        self.legacy_stopping_at = None
        try:
            self.legacy_paths()[0].unlink(missing_ok=True)
        except OSError:
            pass  # a read-only card must not keep the panel in Legacy
        self.page = "home"
        self.render()
        self.update_navigation_buttons()
        if self.closing:
            self.finish_close()
        elif self.args.live_lights:
            self.start_worker(legacy_return=True)

    def recovery_result(self, request, response):
        action, state = request["action"], response["state"]
        if action == "return_legacy":
            self.legacy_returning = False
            if state == "ready" and response.get("fixtures") == 10 and not response.get("manual_blocked"):
                self.recovery.finish_write(request["request_id"])
            else:
                self.recovery.mark_uncertain("Lighting control could not be returned. Press Check connection to try again.")
        elif action in WRITES:
            # Confirmed or not, the panel still owns the lights. A failed result
            # ends the helper; a fresh one reads the lights before the next change.
            self.recovery.finish_write(request["request_id"])
            if action == "blind" and state == "completed":
                self.recovery.clear_blind_block()
            if state != "completed" and not (response.get("status_offline") is True
                                             and response.get("outcome_unknown") is False):
                self.reconnect_after_exit = True
        elif action == "acquire" and state == "ready":
            if response.get("fixtures") != 10:
                self.recovery.mark_uncertain("Installed lights differ from the expected ten.")
                self.fail_worker("Installed lights differ from the expected ten. Ask at the CSCMS Suite (CII 7015).")
            else:
                self.recovery.ready(stable=True)
                if self.recovery.restart_pending:
                    if not self.request("check"):
                        self.fail_worker("Lighting could not be read. Press Check connection to try again.")
                elif response.get("manual_blocked") is True:
                    self.lighting_feedback("Lights are changing, probably a programme. Press Stop before choosing a setting.")
        elif action == "check" and state == "checked":
            if self.recovery.restart_pending:
                if response.get("stable") is not True or response.get("fixtures") != 10 or response.get("manual_blocked"):
                    self.restore_after_restart = None
                    self.lighting_feedback("Lighting could not be confirmed. Press Check connection to try again.")
                    return
                self.recovery.finish_restart_check()
                self.light_state = "ready"
            self.lighting_feedback(response["detail"] if response.get("programme") in ("Sun", "Circ") else "Current light settings checked.")
        elif state == "failed" and action in ("acquire", "check"):
            self.lighting_feedback("Lighting could not be read. Press Check connection to try again.")
        if action not in ("acquire", "check", "return_legacy"):
            return
        restore = self.restore_after_restart
        if state == "failed" or (action == "return_legacy" and self.recovery.restart_pending):
            self.restore_after_restart = None
        elif restore and action != "acquire" and not self.recovery.restart_pending:
            revision, deadline = self.restart_light_revision, self.restore_until
            self.restore_after_restart = None
            self.root.after(300, lambda: self.restore_scene_after_restart(restore, revision, deadline))
