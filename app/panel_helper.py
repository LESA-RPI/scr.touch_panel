"""The light helper process: one request at a time, every reply checked, nothing ever repeated by itself."""

import json
import os
import select
import subprocess
import sys
import uuid
from io import FileIO
from lighting_recovery import CARD_TROUBLE
from panel_common import HELPER_ACTIONS, LIGHT_WRITES, WRITES, light_problem, light_selection
from panel_recovery import BLINDS_UNCONFIRMED
from scr_touch_panel_lights import PRESETS
from time import monotonic

RECONNECTING = "That change could not be confirmed. Reading the lights again…"


class PanelHelper:
    def start_worker(self, legacy_return=False, check_restart=False):
        if self.legacy_active() or self.worker is not None:
            return
        if self.ownership_blocked() and not (legacy_return or check_restart):
            self.lighting_feedback(self.recovery_snapshot().get("detail", "The lights need a check."))
            return
        self.legacy_returning = legacy_return
        command = [sys.executable, "-u", "-B", os.path.join(os.path.dirname(os.path.abspath(__file__)), "scr_touch_panel_lights.py"),
                   "--receipt", "%s.lights-%s.jsonl" % (self.args.journal, uuid.uuid4().hex[:8]),
                   "--expected-master", self.args.expected_master]
        if self.args.status_url:
            command.extend(["--status-url", self.args.status_url])
        self.release_confirmed = self.light_changes_requested = False
        self.worker_started, self.helper_stopping_at = monotonic(), None
        try:
            self.worker = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=sys.stderr, bufsize=0)
            if isinstance(self.worker.stdin, FileIO) and sys.platform.startswith("linux"):
                os.set_blocking(self.worker.stdin.fileno(), False)
        except OSError:
            if self.worker is not None:
                self.worker.stdin.close()
                self.worker.terminate()  # No acquire or hardware command was sent.
            self.worker = None
            self.light_state = "failed"
            if legacy_return:
                self.legacy_returning = False
                self.recovery.mark_uncertain()
            self.status_text.set("The light controls could not start. See Help → Lights don't respond.")
            self.lighting_feedback("The lights cannot be controlled right now.")
            return
        self.light_state = "connecting"
        self.set_confirmed("Not checked")
        self.lighting_feedback("Checking the current light settings…")
        self.worker_buffer = ""
        self.worker_ready = False
        self.light_capabilities = {}
        self.blinds_connected = False

    def request(self, action, arguments=None):
        recovery = self.recovery
        if (self.pending or not self.worker or self.worker.poll() is not None or not self.worker_ready
                or self.legacy_active() or action in WRITES and self.restart_interlock()):
            return False
        self.request_seq += 1
        item = {
            "request_id": self.run_id + ":" + str(self.request_seq),
            "action": action,
            "arguments": arguments or {},
            "sent_monotonic_s": monotonic(),
        }
        self.emit("light_requested", request=item)
        if action in WRITES or action == "return_legacy":
            try:
                recovery.begin_write(item["request_id"], returning=action == "return_legacy",
                                     blind=action == "blind")
            except (RuntimeError, ValueError) as error:
                self.status_text.set(str(error))
                return False
            # A lost pipe response must never permit an unverified controller handoff.
            self.light_changes_requested = True
        elif action == "release":
            self.release_confirmed = False
        self.pending = item
        if action == "blind":  # goes out once the card has the note: flush_unsent_request()
            self.unsent_request = item
        elif not self.send_request(item):
            return False
        if action in LIGHT_WRITES:
            self.light_command_revision += 1
        return True

    def send_request(self, item):
        item["sent_monotonic_s"] = monotonic()
        raw = (json.dumps(item) + "\n").encode("utf-8")
        try:
            # One small atomic pipe write; a stuck helper must never block Tk.
            if len(raw) > 4096 or self.worker.stdin.write(raw) != len(raw):
                raise OSError("Lighting helper pipe is busy")
            self.worker.stdin.flush()
        except OSError as error:
            self.emit("light_controls_lost", detail=str(error))
            self.fail_worker("The light controls stopped answering.")
            return False
        return True

    def poll_worker(self):
        if self.closed:
            return
        started = monotonic()
        try:
            self.poll_worker_once()
        except Exception as error:
            self.fail_worker("Lighting stopped responding. No command will be repeated.")
            self.emit("lighting_recovery_error", detail=str(error)[:240])
        finally:
            if not self.closed:
                self.note_slow_ui("poll_worker", started, self.worker_poll_due)
                self.worker_poll_due = monotonic() + 0.1
                self.root.after(100, self.poll_worker)

    def poll_worker_once(self):
        """One tick of the light path. The order matters and is fixed."""
        if self.closed:
            return
        self.poll_legacy()
        if self.closed:
            return
        self.poll_ancillary()
        self.check_handoff_save()
        self.flush_unsent_request()
        worker = self.worker
        if worker:
            self.watch_worker(worker)
            self.read_worker(worker)
            self.handle_replies()
            if worker.poll() is not None and self.worker_exited(worker):
                return  # the panel finished closing
        self.reconnect_when_due()
        if not self.pending and self.queued_intent and self.intent_timer is None:
            self.dispatch_intent()
        self.show_recovery_saved()

    def poll_ancillary(self):
        """Power, room status, room actions and weather: one failing never stops the light path."""
        for name in ("poll_power", "poll_room_actions", "poll_weather"):
            try:
                getattr(self, name)()
            except Exception as error:
                self.emit("ancillary_poll_error", poll=name, detail=str(error)[:240])

    def check_handoff_save(self):
        """Legacy starts only once the handoff is saved; a failed save stops it."""
        recovery = self.recovery
        if self.release_target == "legacy_save" and not recovery.pending:
            self.release_target = None
            if recovery.error:
                recovery.mark_uncertain()
                self.fail_worker("Legacy did not open. " + CARD_TROUBLE)
            else:
                self.show("legacy")

    def flush_unsent_request(self):
        """The blinds move once the card has the note; without it they stay as they are."""
        unsent, recovery = self.unsent_request, self.recovery
        if unsent is None or recovery.pending:
            return
        self.unsent_request = None
        if recovery.error:
            recovery.clear_blind_block()
            self.fail_worker("The blinds were not moved. " + CARD_TROUBLE)
        else:
            self.send_request(unsent)

    def watch_worker(self, worker):
        """Deadlines for starting, answering and ending."""
        if self.light_state == "connecting" and not self.worker_ready and monotonic() - self.worker_started > 30:
            # No acquire or setter has been sent before initialization.
            worker.terminate()
            self.fail_worker("The light controls took too long to start. Legacy still works.")
            self.lighting_feedback("The lights cannot be controlled right now.")
        if self.pending and monotonic() - self.pending.get("sent_monotonic_s", monotonic()) > 35:
            self.fail_worker("The lights did not confirm in time. Nothing was sent twice.")
        if worker.stdin.closed:
            self.helper_stopping_at = self.helper_stopping_at or monotonic()
            if monotonic() - self.helper_stopping_at > 45:
                worker.kill()  # told to stop but hung: its own deadline was 30 s

    def read_worker(self, worker):
        while select.select([worker.stdout], [], [], 0)[0] and (chunk := os.read(worker.stdout.fileno(), 8192)):
            self.worker_buffer += chunk.decode("utf-8")

    def handle_replies(self):
        """Every complete line is a reply. One that makes no sense ends the helper, in poll_worker()."""
        while "\n" in self.worker_buffer:
            line, self.worker_buffer = self.worker_buffer.split("\n", 1)
            response = json.loads(line)
            if response["state"] == "initialized":
                if self.light_state != "connecting":
                    continue  # too late: this helper was already told to stop
                self.worker_ready = True
                self.adapter_metadata(response)
                self.request("release" if self.release_target or self.closing else
                             "return_legacy" if self.legacy_returning else "acquire")
            elif self.pending and response["request_id"] == self.pending["request_id"]:
                if response["state"] not in (HELPER_ACTIONS[self.pending["action"]], "failed"):
                    raise ValueError("Unexpected lighting reply: %s" % response["state"])
                self.handle_result(response)

    def handle_result(self, response):
        """The reply to the pending request: record it, show it, then move on."""
        completed_request, self.pending = self.pending, None
        action = completed_request["action"]
        self.emit("light_result", result=response)
        state = response["state"]
        # Status refused a Sun/Circ request: nothing was sent and the helper stays.
        status_offline = (state == "failed" and response.get("status_offline") is True
                          and response.get("outcome_unknown") is False)
        self.adapter_metadata(response)
        self.light_state = {
            "completed": "ready",
            "released": "disconnected",
            "checked": "failed" if self.ownership_blocked() else "ready",
        }.get(state, "ready" if status_offline else state)
        detail = response.get("detail", "Lighting ready.")
        if status_offline:
            detail = "Sun and Circ are unavailable: the room service is offline. On, off and scenes still work."
        elif state == "failed":
            # Full exception text remains in the emitted result/receipt.
            # Keep the touch feedback bounded, even for verbose ROS errors.
            detail = (BLINDS_UNCONFIRMED if action == "blind" else
                      "That change could not be confirmed." if action in LIGHT_WRITES else
                      "Lighting could not be read.")
        if state == "completed" and action not in ("programme", "blind"):
            self.set_confirmed(light_selection(action, completed_request["arguments"]), response)
            detail = "Light settings confirmed."
        elif state == "completed" and action == "programme" and "power" not in response:
            self.set_confirmed("Programme started")
        elif "power" not in response and state == "ready":  # two readings differed: nothing is confirmed
            detail = "Lighting ready."
            self.set_confirmed("Lights are changing")
        elif "power" in response and (state in ("ready", "completed") or response.get("stable") is True):
            if state != "checked":  # connected, or Sun/Circ stopped
                detail = "Lighting ready."
            baseline = response.get("baseline")
            self.set_confirmed(baseline if baseline in PRESETS else "Current room settings",
                               response)
            if self.confirmed_scene == "Gradient":
                self.confirmed_light = "Gradient"
        elif state == "released":
            self.set_confirmed("Session ended")
        if action != "blind" and not status_offline:  # those two leave the lights as they were
            self.sliders_follow(action, completed_request["arguments"], response)
            self.remember_for_undo(action, completed_request["arguments"], response)
        self.lighting_feedback(detail)
        self.recovery_result(completed_request, response)
        self.status_text.set("" if state in ("ready", "completed", "checked") or status_offline else detail)
        if action == "release":
            self.release_confirmed = state == "released" and response.get("preserved") is True
            if self.power and self.power.phase == "restoring":
                self.power_cleanup_confirmed = self.release_confirmed
                if not self.release_confirmed:
                    self.power.fail("The lights did not confirm, so the panel stays on.")
            if not self.release_confirmed:
                self.light_state = "failed"
                self.release_target = None
                self.status_text.set("The lights did not confirm. Press Check connection before changing them.")
        elif self.release_target and (state != "failed" or status_offline):
            self.request("release")
        elif state == "failed" and not status_offline:
            self.release_target = None
            self.cancel_intent()
            if action != "blind":
                detail += " " + (RECONNECTING if self.reconnect_after_exit else "Press Check connection to try again.")
            self.status_text.set(detail)
        elif self.queued_intent and self.intent_timer is None:
            self.dispatch_intent()
        self.refresh_page()

    def adapter_metadata(self, response):
        previous = self.blinds_connected
        self.light_capabilities = response.get("capabilities", self.light_capabilities)
        self.blinds_connected = response.get("blinds_connected", previous) is True
        self.programme = response.get("programme", self.programme)
        self.light_problem = light_problem(response, self.light_problem)
        if previous != self.blinds_connected and self.showing("settings/preferences"):
            self.render()

    def worker_exited(self, worker):
        """The helper ended. Returns True when that finished closing the panel."""
        if self.pending or self.light_state != "disconnected":
            self.fail_worker("The light controls stopped. Press Check connection to try again.")
            if self.reconnect_after_exit:
                self.status_text.set(RECONNECTING)
        else:
            self.command_lost()
        self.worker = None
        target, self.release_target = self.release_target, None
        if self.closing:
            self.finish_close()
            return True
        if self.reconnect_after_exit:
            self.reconnect_after_exit = False
            if target is None and not self.ownership_blocked():
                self.start_worker()  # Read-only acquire; the failed command is never repeated.
        if target == "legacy":
            if worker.returncode == 0 and self.release_confirmed:
                self.show("legacy")
            else:
                self.status_text.set("The lights did not confirm, so Legacy stayed closed. Press Check connection.")
        elif target == "power":
            self.power_after_release(worker.returncode)
        elif target == "check_connection":
            self.start_worker(legacy_return=True)
        self.refresh_page()
        return False

    def show_recovery_saved(self):
        recovery = self.recovery
        saved = (recovery.pending, recovery.error, recovery.state)
        if saved != self.recovery_displayed:
            self.recovery_displayed = saved
            self.refresh_page()

    def fail_worker(self, message):
        """The one way a helper failure ends: nothing pending, nothing resent, helper told to stop.

        State changes come first, so a later display error cannot leave a command pending."""
        self.pending = self.unsent_request = None
        self.light_state = "failed"
        self.worker_ready = False
        self.worker_buffer = ""
        self.command_lost()
        if self.worker and self.worker.poll() is None and not self.worker.stdin.closed:
            try:
                self.worker.stdin.close()
            except (IOError, OSError):
                pass
        self.cancel_intent()
        self.status_text.set(message)
        self.lighting_feedback(RECONNECTING if self.reconnect_after_exit else "The lights cannot be controlled. Press Check connection to try again.")
        self.refresh_page()
