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
from room_actions import RESTARTS
from panel_common import GAP
from scr_touch_panel_lights import PRESETS


BLINDS_UNCONFIRMED = "Blinds may not have finished moving. Check them, then press Check connection."
# Room services leak memory; restart them weekly in the quiet hour when nobody is using the panel.
AUTO_RESTART_DAYS, AUTO_RESTART_HOUR, AUTO_RESTART_IDLE_S = 7, 4, 2 * 3600
RESTART_NAMES = {"restart-lights": "Restart lights", "power-cycle-lights": "Power-cycle lights",
                 "restart-services": "Restart room services"}
# System's ladder of fixes, gentlest first: (button, what happens).
FIXES = [
    ("Check connection", "Changes nothing."),
    ("Restart lights", "Lights stay on. 30 s."),
    ("Restart room services", "All room software. 2 min."),
    ("Power-cycle lights", "Dark for about 1 min."),
    ("Restart panel", "This screen. 1 min."),
    ("Shut down panel", "Before unplugging it."),
]
RESTART_NOTES = {
    "restart-lights": "The light software restarts and the panel checks all ten lights, about 30 seconds. The lights stay on. If a light is not answering, they are also switched off and on, and the room is dark for about a minute.",
    "power-cycle-lights": "The ceiling lights are switched off and on at the power strip. The room is dark for about a minute, then the panel checks all ten lights. Use this when a light is still missing after Restart lights.",
    "restart-services": "All the room computer's software restarts: lights, blinds, sensors, Sun/Circ and the TV display. The lights stay as they are; controls pause for about 2 minutes. Use this when the room feels slow or Room health asks for it.",
}


class PanelRecovery:
    restart_verb = "restart-lights"  # the room action of the current or last restart

    def init_recovery(self):
        path = getattr(self.args, "lighting_state", None)
        room_actions = getattr(self, "room_actions", None)
        if self.args.live_lights and (self.keep_switcher or (room_actions and room_actions.configured)) and not path:
            socket = getattr(self.args, "control_socket", None)
            path = (socket + ".lighting.json") if socket else str(Path.home() / ".cache/scr-panel/lighting-ownership.json")
        self.recovery = LightingRecovery(path, background=True)
        self.legacy_process = None
        self.legacy_previous_pid = None
        self.legacy_stopping_at = None
        self.legacy_killed = False
        self.legacy_returning = False
        self.reconnect_after_exit = False
        self.legacy_start_requested = self.mode == "original"
        if self.args.live_lights and (self.mode == "original" or self.recovery.state["status"] == "legacy"):
            self.mode = "room"

    def startup_lighting(self):
        if not self.args.live_lights:
            return
        self.legacy_previous_pid = self.previous_legacy_pid()
        if self.recovery.state["status"] == "legacy" or self.legacy_previous_pid is not None:
            self.stop_legacy()
        elif self.legacy_start_requested:
            self.show("original")
        elif not self.ownership_blocked():
            self.start_worker()

    def command_lost(self, reason):
        recovery = getattr(self, "recovery", None)
        if recovery is None or recovery.error:
            return
        if getattr(self, "legacy_returning", False):
            self.legacy_returning = False
            recovery.mark_uncertain(reason)
        elif getattr(recovery, "request_id", None):
            recovery.finish_write(recovery.request_id)
            self.reconnect_after_exit = True

    def ownership_blocked(self):
        recovery = getattr(self, "recovery", None)
        # The current write may finish, but no new actuator may start while it is pending.
        return bool(self.restart_interlock() or (recovery and (recovery.error or recovery.pending or recovery.state["status"] != "normal")))

    def restart_in_progress(self):
        return (getattr(self, "restart_save_started", None) is not None
                or getattr(getattr(self, "room_actions", None), "running", None) in RESTARTS)

    def restart_interlock(self):
        if self.restart_in_progress():
            return "Wait for the restart to finish."
        if getattr(getattr(self, "recovery", None), "restart_pending", False):
            return "Run Check connection before continuing."
        return None

    def legacy_entry_blocker(self):
        restart = self.restart_interlock()
        if restart:
            return restart
        recovery = getattr(self, "recovery", None)
        if recovery is not None and (recovery.error or recovery.pending):
            return self.recovery_snapshot()["detail"]
        if (self.light_state == "failed" and getattr(self, "light_changes_requested", False)
                and (recovery is None or recovery.state["status"] == "normal")):
            return "Light result unconfirmed. Check the receipt before switching controllers."
        return None

    def recovery_snapshot(self, ignore_touch=False):
        recovery = getattr(self, "recovery", None)
        if recovery is None:
            return {"status": "normal", "can_check": False, "write_blocked": False}
        result = recovery.public()
        if self.mode == "original":
            result.update(status="legacy", title="Legacy is open", detail="The original room app controls the lights. Return Home to use Beta.", can_check=False, write_blocked=True)
        elif self.recovery.pending and not self.recovery.error:
            result.update(status="writing", title="Saving lighting recovery", detail="Controls return after the recovery record is saved.", can_check=False, write_blocked=True)
        elif getattr(self, "legacy_returning", False):
            result.update(status="returning", title="Returning lighting control", detail="Stopping Sun/Circ and checking current settings. Light levels are kept.", can_check=False, write_blocked=True)
        elif self.light_state == "connecting" and not self.ownership_blocked():
            result.update(status="checking", title="Checking lighting connection", detail="Reading current settings. The lights will stay as they are.", can_check=False)
        elif result["status"] == "normal" and self.light_state not in ("ready", "applying"):
            result.update(status="offline", title="Lighting connection unavailable", detail="Check the connection without changing the lights.")
        if self.pending and self.pending.get("action") == "check":
            result.update(status="checking", title="Checking lighting", detail="Reading settings safely.", can_check=False)
        actions = getattr(self, "room_actions", None)
        if self.restart_in_progress():
            title = {"restart-services": "Restarting room services",
                     "power-cycle-lights": "Power-cycling lights"}.get(self.restart_verb, "Restarting lights")
            result.update(status="restarting", title=title,
                          detail=(actions.progress if actions.running in RESTARTS else
                                  "Saving the lighting recovery checkpoint.") or "Working on the room computer.",
                          can_check=False, write_blocked=True)
        problem = getattr(self, "light_problem", "")
        if problem and result["status"] in ("uncertain", "offline"):
            # Say which light is out before asking for another check.
            result["detail"] = problem + " " + result["detail"]
        if (result["status"] in ("uncertain", "offline") and not recovery.restart_pending and actions is not None
                and actions.configured and self.args.live_lights):
            result["detail"] += " If that does not help, press Restart lights."
        result["can_check"] = bool(result["can_check"] and self.args.live_lights and not self.pending and not self.queued_intent and not self.power_busy() and not self.release_target and not self.closing and (ignore_touch or not self.press_active) and self.mode != "original" and not self.legacy_alive() and getattr(self, "legacy_stopping_at", None) is None)
        if self.worker and (not getattr(self, "worker_ready", False) or self.worker.stdin.closed or self.worker.poll() is not None):
            result["can_check"] = False
        return result

    def recovery_contents(self, parent):
        card = tk.Frame(parent, bg=self.bg)
        card.pack(fill="x", pady=(GAP, 0))
        # System always shows its three fixes in one equal row; elsewhere only what helps now.
        card._system = self.mode == "health"
        actions = [self.check_connection_after_release, self.restart_lights_pressed,
                   lambda: self.restart_lights_pressed("restart-services"),
                   lambda: self.restart_lights_pressed("power-cycle-lights"),
                   lambda: self.confirm_power("reboot"), lambda: self.confirm_power("shutdown")]
        self.services_button = self.power_cycle_button = None
        if card._system:
            # Status goes under the buttons, so changing text never moves a touch target.
            self.recovery_label = self.wrap_label(self.label(card))
            buttons = self.action_grid(card, [(text, action, note) for (text, note), action in zip(FIXES, actions)], 3)
            card._grid = buttons[0].master.master
            self.recovery_button, self.restart_button, self.services_button, self.power_cycle_button = buttons[:4]
            self.power_buttons = [(buttons[4], "reboot"), (buttons[5], "shutdown")]
            stuck = tk.Frame(card, bg=self.bg)
            stuck.pack(fill="x", pady=(GAP, 0))
            self.legacy_button = self.button(stuck, "Legacy", lambda: self.show("original"))
            self.legacy_button.pack(side="right")
            self.wrap_label(self.label(stuck, "Still stuck? Open Legacy, the original app, or ask at the CSCMS Suite (CII 7015).",
                                       "small", True)).pack(side="left", fill="x", expand=True, padx=(0, 2 * GAP))
        else:
            row = tk.Frame(card, bg=self.bg)
            row.pack(anchor="w", pady=(0, GAP))
            self.recovery_button, self.restart_button = [
                self.button(row, text, action) for (text, _), action in zip(FIXES[:2], actions)]
            # Buttons above the explanation: changing text never moves a touch target.
            self.recovery_label = self.wrap_label(self.label(card))
            self.recovery_label.pack(fill="x")
        self.recovery_label._card = card
        self.update_recovery_view()

    def update_recovery_view(self):
        label = getattr(self, "recovery_label", None)
        if label is None or not label.winfo_exists():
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
        if card._system:
            text = "" if status == "normal" else state.get("title", "") + ". " + detail
        elif status == "returning":
            text = "Reading current settings before everyday controls return."
        else:
            text = detail
        problem = getattr(self, "light_problem", "")
        if problem and status in ("normal", "writing") and problem not in text:
            text = problem
        if blocker and not self.restart_interlock():
            text += " " + blocker
        blind_blocked = not card._system and self.blind_state()["blocked"]
        if blind_blocked:
            text = BLINDS_UNCONFIRMED if status == "normal" else text + " " + BLINDS_UNCONFIRMED
        if label.cget("text") != text:
            label.config(text=text)
        if card._system and bool(text) != bool(label.winfo_manager()):  # no empty line
            label.pack(fill="x", pady=(0, GAP), after=card._grid) if text else label.pack_forget()
        show_card = card._system or show_restart or blind_blocked or (
            self.args.live_lights and status not in ("normal", "writing")
        )
        if show_card and not card.winfo_manager():
            card.pack(fill="x", pady=(GAP, 0))
        elif not show_card and card.winfo_manager():
            card.pack_forget()

        checking = status == "checking"
        text = "Checking…" if checking else "Check connection"
        style = "normal" if state["can_check"] else "disabled"
        if button.cget("text") != text or button.cget("state") != style:
            button.config(text=text, state=style)
        if card._system:  # fixed row: only text and state change
            for verb, widget in (("restart-lights", restart), ("restart-services", self.services_button),
                                 ("power-cycle-lights", self.power_cycle_button)):
                busy = status == "restarting" and self.restart_verb == verb
                text = "Restarting…" if busy else RESTART_NAMES[verb]
                style = "disabled" if blocker or not show_restart else "normal"
                if widget.cget("text") != text or widget.cget("state") != style:
                    widget.config(text=text, state=style)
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
            text = "Restarting…" if status == "restarting" else "Restart lights"
            style = "disabled" if blocker else "normal"
            if restart.cget("text") != text or restart.cget("state") != style:
                restart.config(text=text, state=style)
            if not restart.winfo_manager():
                restart.pack(side="left", padx=(GAP, 0))
        elif restart.winfo_manager():
            restart.pack_forget()

    # ---------- Restart lights (room computer action) ----------

    def restart_lights_available(self, state=None):
        actions = getattr(self, "room_actions", None)
        if not (actions and actions.configured and self.args.live_lights):
            return False
        state = state or self.recovery_snapshot(ignore_touch=True)
        return bool(getattr(self, "light_problem", "") or state["status"] in ("uncertain", "offline", "restarting"))

    def restart_lights_blocker(self):
        interlock = self.restart_interlock()
        if interlock:
            return interlock
        actions = getattr(self, "room_actions", None)
        if not (actions and actions.configured and self.args.live_lights):
            return "Restart lights is unavailable."
        if actions.running:
            return "The room status check is running. Try again when it finishes."
        if self.recovery.error or self.recovery.pending:
            return "Wait for lighting recovery to finish saving or ask at the CSCMS Suite (CII 7015)."
        if self.mode == "original" or self.legacy_alive() or getattr(self, "legacy_stopping_at", None) is not None:
            return "Close Legacy first."
        if getattr(self, "programme", None) in ("Sun", "Circ"):
            return "Press Stop on Sun/Circ first."
        if self.pending or self.queued_intent or self.release_target or self.closing or self.power_busy():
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
        if self.root.grab_current() is not None:
            return
        name = RESTART_NAMES[verb]
        self.confirmation_dialog(name + "?", RESTART_NOTES[verb], name,
                                 lambda close, say: (close(), self.confirm_restart_lights(verb)))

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
            elif getattr(self, "confirmed_intent", None):
                self.restore_after_restart = ("apply", self.confirmed_intent)
        self.restart_light_revision = getattr(self, "light_command_revision", 0)
        self.restart_verb = verb
        self.cancel_intent()
        try:
            self.recovery.begin_restart()
        except RuntimeError:
            self.restore_after_restart = None
            self.lighting_feedback("The restart checkpoint could not be saved. Ask at the CSCMS Suite (CII 7015).")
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
            self.lighting_feedback("The restart checkpoint could not be saved in time. Press Check connection or ask at the CSCMS Suite (CII 7015).")
        elif self.room_actions.start(self.restart_verb):
            self.emit("room_action", verb=self.restart_verb)
        else:
            self.restore_after_restart = None
            self.lighting_feedback("The room computer could not be reached. Press Check connection.")
        self.update_light_buttons()

    def poll_room_actions(self):
        actions = getattr(self, "room_actions", None)
        if actions is None:
            return
        status_started = False
        if getattr(self, "restart_save_started", None) is not None:
            self.start_saved_restart()
        elif self.auto_restart_due():
            self.auto_restart_day = localtime().tm_yday  # one try a night, whatever the outcome
            self.emit("auto_restart", age_days=actions.status.get("services_age_days"))
            self.confirm_restart_lights("restart-services")
        elif actions.due() and self.mode != "original":
            status_started = actions.start("status")
        before = actions.progress
        result = actions.poll()
        if result is None:
            if status_started or actions.progress != before or self.mode == "health":
                self.refresh_room_views()
            return
        if result["verb"] in RESTARTS:
            self.emit("room_action_result", result=result)
            outcome = result.get("result")
            if outcome == "refused":
                self.restore_after_restart = None  # nothing was changed, so nothing to put back
            if outcome in ("done", "partial", "refused"):
                self.lighting_feedback(result.get("detail", "Lights restarted.") + " Checking the lights.")
                actions.status_at = None  # refresh Room services soon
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

    def auto_restart_due(self):
        age = (self.room_actions.status or {}).get("services_age_days")
        return (isinstance(age, int) and age >= AUTO_RESTART_DAYS
                and localtime().tm_hour == AUTO_RESTART_HOUR
                and getattr(self, "auto_restart_day", None) != localtime().tm_yday
                and monotonic() - self.last_touch >= AUTO_RESTART_IDLE_S
                and not self.restart_lights_blocker())

    def refresh_room_views(self):
        self.update_recovery_view()
        rows = getattr(self, "diagnostics_rows", None)
        if self.mode == "health" and rows is not None:
            try:
                if rows.winfo_exists() and rows.winfo_ismapped():
                    self.update_room_diagnostics()
            except tk.TclError:
                pass

    def restore_scene_after_restart(self, restore, revision, deadline):
        if (self.light_state != "ready" or self.ownership_blocked()
                or self.pending or self.queued_intent or self.release_target or self.closing
                or self.mode in ("original", "black") or monotonic() > deadline
                or getattr(self, "light_command_revision", 0) != revision):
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
            raise RuntimeError("Wait for the current controller or ask at the CSCMS Suite (CII 7015).")
        self.cancel_intent()
        action = None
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
        process = getattr(self, "legacy_process", None)
        if process is not None:
            return process.poll() is None
        pid = getattr(self, "legacy_previous_pid", None)
        return pid is not None and self.previous_legacy_pid() == pid

    def start_legacy(self):
        if self.worker is not None:
            raise RuntimeError("The lighting helper must exit before Legacy starts")
        if getattr(self, "legacy_process", None) is not None:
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
        process = getattr(self, "legacy_process", None)
        pid = process.pid if process is not None else getattr(self, "legacy_previous_pid", None)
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
        if getattr(self, "legacy_stopping_at", None) is not None:
            return
        self.legacy_stopping_at = time.monotonic()
        self.legacy_killed = False
        self.signal_legacy(signal.SIGTERM)
        self.status_text.set("Closing Legacy before returning lighting control…")

    def poll_legacy(self):
        process = getattr(self, "legacy_process", None)
        if getattr(self, "legacy_stopping_at", None) is None:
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
        self.legacy_paths()[0].unlink(missing_ok=True)
        self.mode = "room"
        self.advanced_page = None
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
        elif action in ("cct", "channels", "gradient", "programme", "blind"):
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
        restore = getattr(self, "restore_after_restart", None)
        if state == "failed" or (action == "return_legacy" and self.recovery.restart_pending):
            self.restore_after_restart = None
        elif restore and action != "acquire" and not self.recovery.restart_pending:
            revision, deadline = self.restart_light_revision, self.restore_until
            self.restore_after_restart = None
            self.root.after(300, lambda: self.restore_scene_after_restart(restore, revision, deadline))
