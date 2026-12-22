"""Ownership and read-first recovery on the existing panel event loop."""

from dataclasses import dataclass
from pathlib import Path
import os
import signal
import subprocess
import time
from time import localtime, monotonic

from lighting_recovery import CARD_TROUBLE, LightingRecovery
from panel_guides import LIGHTS_HELP
from preferences import sync_directory
from room_actions import COMPUTER_BACK_S, COMPUTER_LOOK_S, RESTARTS, STATUS_EVERY_S
from panel_common import WRITES
from scr_touch_panel_lights import PRESETS


BLINDS_UNCONFIRMED = "Blinds may not have finished moving. Check them, then press Check connection."
# The room software leaks memory; restart them weekly in the quiet hour when nobody is using the panel.
RESTART_HINT = " If that does not help, press Restart lights."
SERVICES_RETRY_S, SERVICES_TRIES = 1800, 3  # after a power cut: how often, and then a person has to look
AUTO_RESTART_DAYS, AUTO_RESTART_HOUR, AUTO_RESTART_IDLE_S = 7, 4, 2 * 3600
# How the room is, in a word: (label, tone). The panel's badge and the website's chip show this.
CHECKING, CHECK_NEEDED = ("Checking", "busy"), ("Check needed", "warning")
STATUS = {
    "ready": ("Ready", "good"),
    "applying": ("Sending", "busy"),
    "connecting": CHECKING, "checking": CHECKING, "returning": CHECKING,
    "restarting": ("Restarting", "busy"),
    "failed": CHECK_NEEDED, "uncertain": CHECK_NEEDED,
    "disconnected": ("Offline", "off"),
    "legacy": ("Legacy", "off"),
    "preview": ("Preview", "off"),
}
STATUS_DETAIL = {"ready": "The lights are ready to use.", "applying": "Waiting for the lights to confirm."}


@dataclass
class Restart:
    """The one room restart under way, from the button until the lights were read again."""
    verb: str
    phase: str           # saving, running, away (the room computer reboots), checking
    until: float         # away and checking end here at the latest
    restore: tuple       # the light to put back if its power was cut, ...
    revision: int        # ... unless a newer one was chosen
    earlier: bool        # an earlier restart still needed a good check


class PanelRecovery:
    restart = None
    fixing = None  # the restarts "Fix the lights" has not tried yet, the gentlest first
    services_retry_at = services_tries = 0

    def init_recovery(self):
        path = self.args.lighting_state
        if self.args.live_lights and not path:  # any connected launch: uncertainty must survive a restart
            socket = self.args.control_socket
            path = (socket + ".lighting.json") if socket else str(Path.home() / ".cache/scr-panel/lighting-ownership.json")
        self.recovery = LightingRecovery(path)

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
        returning, self.legacy_returning = self.legacy_returning, False
        if returning:
            recovery.mark_uncertain(reason)
        elif recovery.request_id:
            recovery.finish_write(recovery.request_id)
            self.reconnect_after_exit = True

    def reconnect_when_due(self):
        """After an outage the lights come back by themselves: read them again after 1, 2, 4… 10 minutes.
        It only reads. An uncertain change or an open Legacy still waits for a person."""
        if self.light_state not in ("failed", "disconnected") or self.recovery.state["status"] != "normal":
            self.reconnect_at = None
            if self.light_state == "ready":
                self.reconnect_wait = 60
        elif self.reconnect_at is None:
            self.reconnect_at = monotonic() + self.reconnect_wait
        elif monotonic() >= self.reconnect_at and self.recovery_snapshot()["can_check"]:
            self.reconnect_at, self.reconnect_wait = None, min(600, self.reconnect_wait * 2)
            self.check_connection(acknowledge_blinds=False)

    def ownership_blocked(self):
        return bool(self.restart_interlock() or self.recovery.state["status"] != "normal")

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

    def card_trouble(self):
        """Something could not be written to the memory card: the lighting record, a setting or the log. Or ""."""
        writers = self.recovery, self.preferences, self.journal
        return CARD_TROUBLE if any(writer and writer.error for writer in writers) else ""

    def restarting(self):
        """Which room restart is under way, or None. "Running" is only believed from the connection itself:
        an error here can then never leave the panel waiting. After lost contact it lasts until the time is up."""
        if self.restart and self.restart.phase in ("saving", "away"):
            return self.restart.verb
        return self.room_actions.running if self.room_actions.running in RESTARTS else None

    def restart_interlock(self):
        if self.restarting():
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
            return CARD_TROUBLE if recovery.error else "The panel is getting ready. Try again in a moment."
        if (self.light_state == "failed" and self.light_changes_requested
                and recovery.state["status"] == "normal"):
            return "The lights did not confirm the last change. Press Check connection first."
        return None

    def recovery_snapshot(self, ignore_touch=False):
        recovery = self.recovery
        result = recovery.public()
        if self.page == "legacy":
            result.update(status="legacy", title="Legacy is open", detail="The original room app controls the lights. Return Home to use Beta.", can_check=False)
        elif self.legacy_returning:
            result.update(status="returning", title="Coming back from Legacy", detail="Stopping Sun/Circ and checking current settings. Light levels are kept.", can_check=False)
        elif self.light_state == "connecting" and not self.ownership_blocked():
            result.update(status="checking", title="Checking the lights", detail="Reading the lights. Light levels stay as they are.", can_check=False)
        elif result["status"] == "normal" and self.light_state not in ("ready", "applying"):
            result.update(status="offline", title="The lights are not connected", detail="Press Check connection to read them again. Light levels stay as they are.")
        if self.pending and self.pending.get("action") == "check":
            result.update(status="checking", title="Checking the lights", detail="Reading the lights. Light levels stay as they are.", can_check=False)
        actions = self.room_actions
        if self.restarting():
            title = {"restart-services": "Restarting the room software",
                     "restart-computer": "Restarting the room computer",
                     "power-cycle-lights": "Resetting the light power"}.get(self.restarting(), "Restarting the lights")
            result.update(status="restarting", title=title,
                          detail=(actions.progress if actions.running in RESTARTS else
                                  "Waiting for the room computer to come back." if self.restart and self.restart.phase == "away" else
                                  "Getting ready.") or "Working on the room computer.",
                          can_check=False)
        problem = self.light_problem
        if problem and result["status"] in ("uncertain", "offline"):
            result["title"] = problem  # which light it is says more than that something is wrong
        if (result["status"] in ("uncertain", "offline") and actions is not None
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
        fault = (self.card_trouble() or self.fault_text()) if key == "ready" else ""
        if not self.args.live_lights:
            key = "preview"
        label, tone = CHECK_NEEDED if fault or key == "ready" and self.light_problem else STATUS[key]
        return {"key": key, "label": label, "tone": tone,
                "go": LIGHTS_HELP if self.lights_in_trouble() else "settings/system",  # where the words that help are
                "detail": fault or STATUS_DETAIL.get(key) or recovery["detail"]}

    def problem_text(self):
        """What is wrong with the lights, in words for the page that also has the buttons; "" when nothing is."""
        state = self.recovery_snapshot(ignore_touch=True)
        text = "" if state["status"] == "normal" else state["detail"]
        if self.light_problem and state["status"] in ("normal", "writing"):
            text = "Press Check connection." + RESTART_HINT
        if self.blind_state()["blocked"]:
            text += " " + BLINDS_UNCONFIRMED
        blocker = self.restart_lights_blocker() if self.room_actions.configured and self.args.live_lights else None
        return (text + " " + blocker if blocker and not self.restart_interlock() else text).strip()

    # ---------- Restart lights (room computer action) ----------

    def restart_lights_available(self, state=None):
        actions = self.room_actions
        if not (actions and actions.configured and self.args.live_lights):
            return False
        state = state or self.recovery_snapshot(ignore_touch=True)
        return bool(self.light_problem or state["status"] in ("uncertain", "offline", "restarting"))

    def restart_lights_blocker(self):
        """Why no restart can start now, or None. A failed one does not block the next, stronger one:
        the lights, blinds and Legacy stay blocked until a check passes, but there is always a way on."""
        if self.restarting():
            return self.restart_interlock()
        actions = self.room_actions
        if not (actions and actions.configured and self.args.live_lights):
            return "Restart lights is unavailable."
        if actions.running:
            return "The room computer is busy. Try again in a moment."
        if self.recovery.error or self.recovery.pending:
            return CARD_TROUBLE if self.recovery.error else "The panel is getting ready. Try again in a moment."
        if self.page == "legacy" or self.legacy_active():
            return "Close Legacy first."
        if self.worker and self.programme in ("Sun", "Circ"):  # without contact, the room computer decides
            return "Press Stop on Sun/Circ first."
        if self.light_busy():
            return "Wait for the current light change to finish."
        if self.light_state == "connecting":
            return "Wait for the lighting connection check to finish."
        return None

    def confirm_restart_lights(self, verb="restart-lights"):
        blocker = self.restart_lights_blocker()
        if blocker:
            self.lighting_feedback(blocker)
            self.refresh_page()
            return
        restore = None  # what the room showed, to put back if its power is cut
        if self.confirmed_power != "off" and self.confirmed_scene != "Off":
            restore = ("preset", self.confirmed_scene) if self.confirmed_scene else ("apply", self.room_intent)
        self.services_retry_at = monotonic() + SERVICES_RETRY_S
        earlier = self.recovery.restart_pending
        self.cancel_intent()
        try:
            self.recovery.begin_restart()
        except RuntimeError as error:
            self.lighting_feedback(str(error))
            self.refresh_page()
            return
        self.restart = Restart(verb, "saving", 0, restore, self.light_command_revision, earlier)
        self.light_state = "failed"
        self.step_restart()
        self.refresh_page()

    def step_restart(self):
        """Move the restart on. While it is running, the room computer's answer does that: restart_answered()."""
        restart, recovery, actions = self.restart, self.recovery, self.room_actions
        if not restart:
            return
        late, problem = monotonic() > restart.until, ""
        if restart.phase == "saving" and not recovery.pending:
            if recovery.error or self.closing:
                problem = "Nothing was restarted. " + CARD_TROUBLE
            elif actions.start(restart.verb):
                restart.phase = "running"
                self.emit("room_action", verb=restart.verb)
            else:
                problem = "The room computer could not be reached. Nothing was restarted."
            if problem and not restart.earlier:
                recovery.finish_restart_check()  # so nothing needs to be proven, only read again
                self.reconnect_at = monotonic()
        elif restart.phase == "running" and not actions.running:
            self.restart = None  # its answer was lost to an error; the lights still need a check
        elif restart.phase == "away" and late:
            problem = "The room computer did not come back. Ask at the CSCMS Suite (CII 7015)."
        elif restart.phase == "away" and self.room_software_missing() and actions.start("restart-services"):
            restart.verb, restart.phase = "restart-services", "running"
        elif restart.phase == "checking" and late:
            self.restart = None
        if problem:
            self.restart = None
            self.lighting_feedback(problem)
            self.refresh_page()

    def fix_lights(self):
        """The steps of the help page by themselves: read the lights, then restart only while they do not answer."""
        self.check_connection(ignore_touch=True, acknowledge_blinds=False)
        self.room_actions.result = None  # an old answer says nothing about this one
        self.room_actions.look_soon()  # what to restart depends on what runs there now
        self.fixing = ["restart-lights", "restart-services"]

    def end_fix(self, words):
        if self.fixing is not None:
            self.fixing = None
            self.lighting_feedback(words)

    def step_fix(self):
        """One step, once everything under way is over: were the lights read, or is there something left to try?"""
        actions = self.room_actions
        if (self.fixing is None or self.restart or actions.running or self.recovery.pending or self.light_busy()
                or self.light_state in ("connecting", "applying")):
            return
        if self.light_state == "ready" and not self.light_problem and not self.ownership_blocked():
            return self.end_fix("All ten lights answer.")
        if self.fixing[:1] == ["restart-lights"] and (actions.status or {}).get("ros_master") is False:
            self.fixing.pop(0)  # the lights alone cannot start without the rest
        last = actions.result or {}
        why = last.get("detail", "") if last.get("result") != "done" else ""
        if self.fixing:
            why = "The room computer does not answer." if actions.reachable is False else self.restart_lights_blocker()
        if self.fixing and not why:
            step = self.fixing.pop(0)
            if step != "look":
                return self.confirm_restart_lights(step)
            try:
                return self.check_connection(ignore_touch=True, acknowledge_blinds=False)
            except RuntimeError as error:
                why = str(error)
        self.end_fix((why + " The lights still do not all answer. Try the steps in Help.").strip())

    def restart_answered(self, result):
        restart, outcome, actions = self.restart, result.get("result"), self.room_actions
        if not result.get("power_cycled"):
            restart.restore = None  # the lights stayed as they were
        if result["verb"] == "restart-computer" and outcome == "done":
            restart.phase, restart.until = "away", monotonic() + COMPUTER_BACK_S
            actions.status, actions.status_at = None, actions.clock()  # what it said before no longer counts
            self.lighting_feedback("The room computer is restarting. Controls come back by themselves.")
        elif outcome in ("done", "partial", "refused"):
            restart.phase, restart.until = "checking", monotonic() + 120
            self.lighting_feedback(result.get("detail", "Lights restarted.") + " Checking the lights.")
            try:
                self.check_connection(ignore_touch=True, acknowledge_blinds=False)
            except RuntimeError:
                self.restart = None
            if outcome == "refused":
                self.fixing = self.fixing and []  # somebody needs the room as it is: go no further
            if outcome == "refused" and not restart.earlier:
                self.recovery.finish_restart_check()  # nothing was stopped, so nothing needs to be proven
        else:
            self.restart = None
            if self.fixing is not None:
                self.fixing.insert(0, "look")  # the lights may be back all the same
            self.lighting_feedback((result.get("detail") or "Lights could not be restarted.")
                                   + " Press Check connection before using room controls.")

    def poll_room_actions(self):
        actions, before = self.room_actions, self.room_actions.progress
        self.step_restart()
        phase = self.restart and self.restart.phase
        looking = (phase != "saving" and self.page != "legacy"
                   and actions.due(COMPUTER_LOOK_S if phase == "away" else STATUS_EVERY_S) and actions.start("status"))
        result = actions.poll()
        if result and result["verb"] == "status":
            self.power_reading(result)
            if result.get("ros_master"):
                self.services_tries = 0
            self.note_faults()
            # "Ready" is only as old as the last look: read the lights again when their software is not there.
            if (not actions.reachable or result.get("light_service") is False or result.get("ros_master") is False) and (
                    self.light_state == "ready" and not self.programme and self.recovery_snapshot()["can_check"]):
                self.check_connection(acknowledge_blinds=False)
        elif result:
            self.emit("room_action_result", result=result)
            actions.look_soon()
            if result["verb"] in RESTARTS:
                self.restart_answered(result)
        self.step_fix()
        self.restart_by_itself()
        if result or looking or actions.progress != before:
            self.refresh_page()

    def restart_by_itself(self):
        """The two restarts nobody asks for: after a power cut, and weekly at night."""
        after_power_cut = (self.room_software_missing() and not self.restart
                           and self.services_tries < SERVICES_TRIES and monotonic() >= self.services_retry_at)
        if after_power_cut:
            self.programme = None  # whatever ran before stopped with the computer
            if self.restart_lights_blocker():
                return
            self.services_tries += 1
        elif self.auto_restart_due():
            self.auto_restart_day = localtime().tm_yday  # one try a night, whatever the outcome
        else:
            return
        self.emit("auto_restart", reason="power cut" if after_power_cut else "weekly")
        self.confirm_restart_lights("restart-services")

    def room_software_missing(self):
        """The room computer came up today (a power cut, a restart) and, as always, started nothing by itself.
        Only a look from the last minute counts: since then somebody may have started it."""
        actions = self.room_actions
        status = actions.status or {}
        return bool(actions.reachable and actions.clock() - actions.status_at < 60 and actions.running is None and not self.legacy_active() and self.page != "legacy"
                    and status.get("uptime_days") == 0 and status.get("ros_master") is False)

    def auto_restart_due(self):
        age = (self.room_actions.status or {}).get("services_age_days")
        return (self.settings["weekly_restart"] and isinstance(age, int) and age >= AUTO_RESTART_DAYS and self.room_actions.reachable is True
                and localtime().tm_hour == AUTO_RESTART_HOUR
                and self.auto_restart_day != localtime().tm_yday
                and monotonic() - self.last_touch >= AUTO_RESTART_IDLE_S
                and not self.restart_lights_blocker() and not self.recovery.restart_pending)

    def restart_over(self, restart):
        """The lights were read: only now is the restart over. Put the light back if its power was cut."""
        self.restart = None
        if (not restart.restore or self.light_state != "ready" or self.ownership_blocked()
                or self.light_busy() or self.page in ("legacy", "blank") or monotonic() > restart.until
                or self.light_command_revision != restart.revision):
            return
        kind, value = restart.restore
        if kind == "preset" and (value in PRESETS or value == "Gradient"):
            self.preset(value)
        elif kind == "apply" and value:
            action, arguments = value
            self.apply(action, immediate=True, **arguments)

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
        self.refresh_page()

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
                    self.restart = None
                    # The next check starts fresh: this light process may remember a Sun or Circ that is long gone.
                    self.fail_worker("The lights are still changing. Press Check connection to try again.")
                    return
                self.recovery.finish_restart_check()
                self.light_state = "ready"
            self.lighting_feedback(response["detail"] if response.get("programme") in ("Sun", "Circ") else "Current light settings checked.")
        elif state == "failed" and action in ("acquire", "check"):
            self.lighting_feedback("Lighting could not be read. Press Check connection to try again.")
            if response.get("changing"):  # a restart would stop somebody's work
                self.end_fix("Something else is changing the lights. Press Check connection when it is done.")
        if action not in ("acquire", "check", "return_legacy"):
            return
        restart = self.restart
        if not restart or restart.phase != "checking":
            return
        if state == "failed" or action == "return_legacy":
            self.restart = None
        elif not self.recovery.restart_pending:
            self.root.after(300, lambda: self.restart_over(restart))
