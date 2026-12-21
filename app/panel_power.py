"""Fixed, noninteractive Pi power actions; no shell, new grants or Tk calls."""

from panel_common import alive, enabled, set_changed, update
from time import monotonic
import subprocess
import threading

BUSCTL = "/usr/bin/busctl"
LOGIN1 = (
    "org.freedesktop.login1",
    "/org/freedesktop/login1",
    "org.freedesktop.login1.Manager",
)
METHODS = {"reboot": "RebootWithFlags", "shutdown": "PowerOffWithFlags"}
# systemd v252: flag1 enforces active block inhibitors even for root.
# https://github.com/systemd/systemd/blob/v252/man/org.freedesktop.login1.xml
ROOT_CHECK_INHIBITORS = "1"


def run(arguments):
    return subprocess.run(
        arguments,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
    )


class PowerActions:
    def __init__(self, enabled=False, runner=run):
        self.runner = runner
        self.commands = {}
        self.phase = "checking" if enabled else "unavailable"
        self.message = (
            "Checking power controls…"
            if enabled
            else "Power controls are available on the installed Pi."
        )
        self.operation = None
        self.worker = None
        if enabled:
            self._start(self._probe)

    @property
    def busy(self):
        return self.phase in ("restoring", "saving", "executing")

    def _start(self, function):
        self.worker = threading.Thread(
            target=function, name="scr-panel-power", daemon=True
        )
        self.worker.start()

    def _probe(self):
        try:
            reply = self.runner([
                BUSCTL, "--system", "--no-pager",
                "--allow-interactive-authorization=no", "introspect", *LOGIN1,
            ])
            signatures = {
                fields[0].lstrip("."): fields[2]
                for line in reply.stdout.splitlines()
                for fields in [line.split()]
                if len(fields) >= 3 and fields[1] == "method"
            }
            if reply.returncode or any(signatures.get(method) != "t" for method in METHODS.values()):
                raise RuntimeError(
                    "Safe power controls are unavailable on this system."
                )
            commands = {}
            for operation, method in METHODS.items():
                # Bypass systemctl's separate other-user-session veto while login1
                # still checks real inhibitors, including this user's other apps.
                command = [
                    BUSCTL, "--system", "--allow-interactive-authorization=no",
                    "call", *LOGIN1, method, "t", ROOT_CHECK_INHIBITORS,
                ]
                # List existing permission only; no new grant, prompt or power call.
                reply = self.runner(["/usr/bin/sudo", "-n", "-l", "--"] + command)
                if reply.returncode == 0:
                    commands[operation] = ["/usr/bin/sudo", "-n", "--"] + command
            self.commands = commands
            self.phase = "ready" if commands else "unavailable"
            self.message = (
                "Restart or shut down this Pi after confirmed cleanup."
                if commands
                else "Power controls need permission on this Pi. Ask its maintainer."
            )
        except (OSError, subprocess.TimeoutExpired, RuntimeError):
            self.phase = "unavailable"
            self.message = "Power controls could not be checked. Use the Pi’s normal shutdown controls."

    def prepare(self, operation):
        if self.phase != "ready" or operation not in self.commands:
            raise RuntimeError("This power action is unavailable. Check the panel.")
        self.operation = operation
        self.phase = "restoring"
        self.message = "Finishing lighting control before " + (
            "restart…" if operation == "reboot" else "shutdown…"
        )

    def fail(self, message):
        self.phase = "failed"
        self.message = message

    def execute(self):
        if self.phase != "saving":
            raise RuntimeError("Confirmed cleanup and saved state are required.")
        command = tuple(self.commands[self.operation])
        self.phase = "executing"
        self.message = (
            "Restarting panel…"
            if self.operation == "reboot"
            else "Shutting down panel…"
        )

        def execute_once():
            try:
                result = self.runner(list(command))
                if result.returncode:
                    self.fail(
                        "Power action was refused. Check the Pi; no retry was sent."
                    )
            except (OSError, subprocess.TimeoutExpired):
                self.fail(
                    "Power result is unconfirmed. Check the Pi before trying again."
                )

        self._start(execute_once)



class PanelPower:
    def power_busy(self):
        return bool(self.power and self.power.busy)

    def power_snapshot(self):
        power = self.power
        clear = (self.mode != "original" and self.light_state == "ready" and self.worker is not None
                 and not self.ownership_blocked()
                 and not (self.light_busy() or self.intent_timer or self.slider_drag))
        message = power.message
        if power.phase == "ready" and not clear:
            message = "Wait for confirmed lighting before restarting or shutting down."
        elif power.phase == "failed":
            message += " Power controls stay off until the panel restarts."
            if self.light_state == "disconnected" and self.worker is None:
                message += " Open Legacy, then Home, to reconnect lighting."
        return {
            "available": power.phase == "ready" and clear,
            "actions": {name: name in power.commands for name in ("reboot", "shutdown")},
            "phase": power.phase,
            "message": message,
        }

    def confirm_power(self, operation):
        state = self.power_snapshot()
        if not state["available"] or not state["actions"].get(operation):
            self.status_text.set(state["message"])
            return
        if alive(self.power_dialog):
            return
        restart = operation == "reboot"

        def confirm(close, say):
            try:
                self.request_power(operation, confirmed=True)
            except (ValueError, RuntimeError) as error:
                say(str(error))
                return
            dialog._buttons[0].config(state="disabled")
            self.main_action_ready(dialog._buttons[1], False)
            say("Restarting this screen…" if restart else "Shutting down this screen…")

        dialog = self.confirmation_dialog(
            "Restart panel?" if restart else "Shut down panel?",
            ("This screen and the room website restart, about 1 minute. The lights stay as they are."
             if restart else "This screen and the room website turn off until the panel is "
             "unplugged and plugged back in. The lights stay as they are."),
            "Restart panel" if restart else "Shut down panel", confirm,
            check="Nobody is recording or running an experiment")
        self.power_dialog = dialog
        self.power_dialog_close = dialog._buttons[0]

    def request_power(self, operation, confirmed=False):
        state = self.power_snapshot()
        if confirmed is not True or operation not in ("reboot", "shutdown"):
            raise ValueError("Explicit power confirmation is required.")
        if not state["available"] or not state["actions"][operation]:
            raise RuntimeError(state["message"])
        if self.idle_active:
            self.return_from_idle()
        self.power.prepare(operation)
        self.power_deadline = monotonic() + 45
        self.power_cleanup_confirmed = self.power_checkpoint_saved = False
        self.power_sequence = None
        self.release_target = "power"
        self.emit("power_selected", operation=operation)
        if not self.request("release"):
            self.release_target = None
            self.power.fail("Lighting cleanup could not start. Power action cancelled.")
        self.poll_power()

    def poll_power(self):
        power = self.power
        if power is None:
            return
        if (
            power.busy
            and power.phase != "executing"
            and monotonic() >= self.power_deadline
        ):
            power.fail(
                "Cleanup did not finish. Power action cancelled; check the panel."
            )
        if power.phase == "saving":
            preferences = self.preferences
            recovery = self.recovery
            if self.journal.error or (preferences and preferences.error) or recovery.error:
                power.fail("Local state could not be saved. Power action cancelled.")
            elif self.power_checkpoint_saved and not recovery.pending and (
                preferences is None or preferences.settled.is_set()
            ):
                power.execute()
        state = self.power_snapshot()
        if power.busy or power.phase == "failed":
            set_changed(self.status_text, state["message"])
        elif self.mode == "health" and self.advanced_page == "system":
            # Footer speaks only when power actions are unavailable, and says why.
            set_changed(self.status_text, "" if state["available"] else state["message"])
        for button, operation in self.power_buttons:
            update(button, state=enabled(state["available"] and state["actions"][operation]))
        update(self.power_dialog_close, state=enabled(not power.busy))

    def power_after_release(self, returncode):
        if self.power.phase != "restoring":
            return
        if not self.power_cleanup_confirmed or returncode != 0:
            self.power.fail("Lighting cleanup is unconfirmed. Power action cancelled.")
            return
        self.power.phase = "saving"
        self.power.message = "Saving local state before " + (
            "restart…" if self.power.operation == "reboot" else "shutdown…"
        )
        try:
            self.power_sequence = self.emit(
                "power_requested", operation=self.power.operation
            )
        except (IOError, OSError):
            self.power.fail("Power request could not be saved. Power action cancelled.")
