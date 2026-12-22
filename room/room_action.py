#!/usr/bin/env python
"""Fixed room actions the touch panel may run on the room computer.

Installed on the room computer and reached only through one dedicated SSH key
whose authorized_keys entry forces this script. The requested verb arrives in
SSH_ORIGINAL_COMMAND (or argv for a manual run). Nothing free-form is accepted.

  status          read-only facts: lights, light service, ROS, Status, memory, power
  restart-lights  restart the light service; power-cycle the lights outlet first
                  only when a light is off the network
  power-cycle-lights  restart-lights, always switching the lights outlet off and on
  restart-services  restart every room service (ROS and Status) to free the memory
                  their tmux server leaks; refused if anything else is in use
  outlet-tof-on, outlet-tof-off, outlet-hvac-on, outlet-hvac-off
                  switch one outlet of the power strip and read it back
  restart-computer  reboot this computer, with the same checks as restart-services;
                  refused unless it can come back without anyone at its keyboard

Every line printed is one JSON object; the last one has "result". Python 2.7
(the room computer's ROS Indigo) and Python 3 compatible. Credentials are read
from the room's existing scripts and are never printed.
"""
from __future__ import print_function

import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time

try:
    from shlex import quote
except ImportError:  # Python 2.7
    from pipes import quote

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".cache", "scr-panel-recovery")
# Addresses come from the room's own files, so none are kept in this repository.
LIGHT_CONF = HOME + "/catkin_ws/src/scr_control/scripts/lights/SCR_OctaLight_conf.txt"
POWER_CLIENT = HOME + "/scr.status_display/Clients/Power_Client.py"
COORDINATES = ["0 0", "0 2", "1 1", "2 0", "2 2", "3 0", "3 2", "4 1", "5 0", "5 2"]
LIGHTS_OUTLET = 2
SHOWN_OUTLETS = {2: "Lights", 3: "TOF sensors", 8: "HVAC"}
SWITCHED = {"tof": 3, "hvac": 8}
COOLDOWN_S = 300
# Brackets and "python" keep pgrep from matching shells that only mention the name.
SERVER = "python.*[S]CR_OctaLight_server.py"
WINDOW = "ROS:octa_light"
START = "rosrun scr_control SCR_OctaLight_server.py"
SESSIONS = {"ROS", "Status"}
# ROS nodes of the room services and the panel's helper; anything else is someone's work.
NODES = {"/COS_server", "/HVAC_server", "/OctaLight_server", "/blind_server", "/rosout",
         "/time_of_flight_server"}
START_ROS = "cd ~/catkin_ws/src/scr_control && bash -ic 'python startROS.py'"
START_STATUS = "cd ~/scr.status_display && DISPLAY=:0 bash -ic 'python startStatus.py'"
ROS = ("source /opt/ros/indigo/setup.bash; source %s/catkin_ws/devel/setup.bash; "
       "export ROS_MASTER_URI=http://localhost:11311; " % HOME)


def say(**values):
    """One JSON line; a dropped connection must never stop a restart half way."""
    try:
        print(json.dumps(values, sort_keys=True))
        sys.stdout.flush()
    except (IOError, OSError):
        pass


def lights():
    """The ten light addresses, from the light service's own configuration."""
    found = []
    for line in open(LIGHT_CONF):
        line = line.strip()
        if line == "-":
            break
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", line):
            found.append(line)
    return found


def pdu_address():
    found = re.search(r"UdpTransportTarget\(\(\s*['\"]([^'\"]+)['\"]\s*,\s*(\d+)",
                      open(POWER_CLIENT).read())
    return found.group(1), int(found.group(2))


def run(command, timeout=20):
    """Run a shell command with a deadline; return (code, output)."""
    full = "timeout %d bash -c %s" % (timeout, quote(command))
    process = subprocess.Popen(full, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               close_fds=True)
    output = process.communicate()[0].decode("utf-8", "replace")
    return process.returncode, output


def answering():
    return [ip for ip in lights()
            if subprocess.call(["ping", "-c", "1", "-W", "1", ip],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE) == 0]


def server_pid():
    code, output = run("pgrep -f '%s'" % SERVER, 5)
    pids = [int(p) for p in output.split()]
    return pids[0] if len(pids) == 1 else None if not pids else -1


def server_pane(pid):
    """The tmux pane whose shell runs the light service, remembered for later starts."""
    saved = os.path.join(STATE, "light-service-pane")
    code, output = run("tmux list-panes -t %s -F '#{pane_id} #{pane_pid} #{pane_current_command}'" % WINDOW, 5)
    panes = dict((line.split()[0], line.split()[1:]) for line in output.splitlines() if len(line.split()) == 3)
    if code or not panes:
        return None, None
    if pid:
        code, parent = run("ps -o ppid= -p %d" % pid, 5)
        for pane, (shell, command) in panes.items():
            if shell == parent.strip():
                open(saved, "w").write(pane)
                return pane, command
    pane = open(saved).read().strip() if os.path.exists(saved) else None
    return (pane, panes[pane][1]) if pane in panes else (None, None)


def programme_running():
    code, output = run("pgrep -f '[s]un.py|[c]irc.py'", 5)
    return bool(output.split())


def port_open(port):
    host = run("hostname -I", 3)[1].split()[:1] or ["127.0.0.1"]
    return any(run("echo > /dev/tcp/%s/%d" % (h, port), 3)[0] == 0 for h in ["127.0.0.1"] + host)


def readings():
    """Two passes of all ten lights through the light service; None if any is empty."""
    passes = []
    for _ in range(2):
        values = []
        for xy in COORDINATES:
            code, output = run(ROS + "rosservice call /get_sources " + xy, 15)
            match = re.search(r"sources: \[([^\]]*)\]", output)
            if code or not match or not match.group(1).strip():
                return None
            values.append(match.group(1))
        passes.append(values)
    return passes


def settled_readings():
    """Retry readings() for up to 45 s: a new light service first connects to every light."""
    deadline, passes = time.time() + 45, None
    while time.time() < deadline and not passes:
        time.sleep(3)
        passes = readings()
    return passes


def memory():
    info = dict(line.split(":", 1) for line in open("/proc/meminfo"))
    kb = lambda key: int(info[key].split()[0])

    def rss(pattern):
        code, output = run("ps -C %s -o rss= 2>/dev/null || true" % pattern, 5)
        return sum(int(v) for v in output.split()) // 1024

    code, status = run("ps -eo rss,args | grep '[S]tatus_v4.py' | awk '{s+=$1} END {print s+0}'", 5)
    return {"available_mb": kb("MemAvailable") // 1024 if "MemAvailable" in info else
            (kb("MemFree") + kb("Cached")) // 1024,
            "total_mb": kb("MemTotal") // 1024,
            "swap_used_mb": (kb("SwapTotal") - kb("SwapFree")) // 1024,
            "tmux_mb": rss("tmux"), "status_mb": int(status.split()[0]) // 1024}


class Pdu(object):
    def __init__(self):
        from pysnmp.entity.rfc3413.oneliner import cmdgen
        from pysnmp.proto import rfc1902
        self.cmdgen, self.rfc1902 = cmdgen, rfc1902
        self.gen = cmdgen.CommandGenerator()
        self.read = self.community(HOME + "/scr.status_display/Clients/Power_Client.py")
        self.write = self.community("/usr/local/RaritanServer.py")

    @staticmethod
    def community(path):
        return re.search(r"CommunityData\(\s*['\"]([^'\"]+)['\"]", open(path).read()).group(1)

    def target(self):
        return self.cmdgen.UdpTransportTarget(pdu_address(), timeout=3, retries=1)

    def get(self, oid):
        error, status, index, rows = self.gen.getCmd(
            self.cmdgen.CommunityData(self.read), self.target(), oid)
        if error or status:
            raise RuntimeError("Power strip did not answer")
        return int(rows[0][1])

    def outlet_on(self, n):
        return self.get("1.3.6.1.4.1.13742.6.4.1.2.1.3.1.%d" % n) == 7

    def watts(self):
        return self.get("1.3.6.1.4.1.13742.6.5.2.3.1.4.1.1.5")

    def switch(self, n, on):
        if n not in SHOWN_OUTLETS:
            raise ValueError("This outlet may not be switched")
        error, status, index, rows = self.gen.setCmd(
            self.cmdgen.CommunityData(self.write), self.target(),
            (self.cmdgen.MibVariable("1.3.6.1.4.1.13742.6.4.1.2.1.2.1.%d" % n),
             self.rfc1902.Integer(1 if on else 0)))
        if error or status:
            raise RuntimeError("Power strip refused the switch")

    def wait(self, n, on, seconds=15):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if self.outlet_on(n) == on:
                return True
            time.sleep(0.5)
        return False

    def restore(self, n, seconds=60):
        """Switch on until it reads back on: one lost reply must never leave the room dark."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            for attempt in (lambda: self.switch(n, True), lambda: self.wait(n, True, 5)):
                try:
                    if attempt():
                        return True
                except Exception:
                    pass  # no answer: the switch may still have worked, so read it, then try again
            time.sleep(1)
        return False


def climate():
    """The HVAC readings the TV display last asked for, from the ROS log; the HVAC itself is not asked,
    because its one connection is shared. Readings older than ten minutes do not count."""
    code, output = run("tail -c 20000 ~/.ros/log/latest/rosout.log", 5)
    found = {}
    for when, name, value in re.findall(r"^(\d+)\.\d+ .*HVAC message is (t[1-5]|rh|co2) reading is ([\d.]+)", output, re.M):
        if time.time() - int(when) < 600:
            found[name] = float(value)
    return {"temperatures_c": [found[name] for name in ("t1", "t2", "t3", "t4", "t5") if name in found],
            "humidity": found.get("rh"), "co2_ppm": found.get("co2")}


def status():
    up = answering()
    result = {
        "lights_answering": len(up),
        "lights_missing": len(set(lights()) - set(up)),
        "light_service": server_pid() not in (None, -1),
        "ros_master": port_open(11311),
        "status_service": port_open(5000),
        "programme_running": programme_running(),
        "memory": memory(),
        "services_age_days": services_age_days(),
        "uptime_days": int(float(open("/proc/uptime").read().split()[0]) // 86400),
        "can_restart_computer": can_restart_computer(),
        "climate": climate(),
    }
    try:
        pdu = Pdu()
        result["power"] = {"watts": pdu.watts(),
                           "outlets": dict((name, pdu.outlet_on(n))
                                           for n, name in SHOWN_OUTLETS.items())}
    except Exception:
        result["power"] = None
    say(result="status", **result)


def services_age_days():
    code, output = run("ps -C tmux -o etimes=", 5)
    ages = [int(v) for v in output.split() if v.isdigit()]
    return max(ages) // 86400 if ages else None


def start_light_service(pane, previous_pid):
    deadline = time.time() + 10  # the stopped service may take a moment to leave the pane
    while True:
        current_pane, command = server_pane(None)
        if current_pane == pane and command in ("bash", "-bash"):
            break
        if time.time() >= deadline:
            raise RuntimeError("The light service window is busy")
        time.sleep(0.5)
    if server_pid() is not None:
        raise RuntimeError("A light service is already running")
    if run("tmux send-keys -t %s %s Enter" % (pane, quote(START)), 5)[0]:
        raise RuntimeError("The light service could not be started")
    deadline = time.time() + 40
    while time.time() < deadline:
        pid = server_pid()
        if pid not in (None, -1, previous_pid):
            return
        time.sleep(1)
    raise RuntimeError("The light service did not start")


def only_one():
    """The lock every action holds (keep it referenced), or None after refusing."""
    os.makedirs(STATE) if not os.path.isdir(STATE) else None
    # Programs started here (the room software's tmux) must not inherit the lock and hold it.
    lock = open(os.path.join(STATE, "actions.lock"), "a")
    fcntl.fcntl(lock, fcntl.F_SETFD, fcntl.fcntl(lock, fcntl.F_GETFD) | fcntl.FD_CLOEXEC)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except IOError:
        return say(result="refused", detail="Another room action is still running.")
    return lock


def begin(name):
    """Preflight of the restarts: one at a time, a cooldown, and no Sun/Circ. Returns the
    held lock and the cooldown stamp, or None after refusing."""
    lock = only_one()
    if not lock:
        return None
    stamp = os.path.join(STATE, name + ".last")
    if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < COOLDOWN_S:
        return say(result="refused", detail="This was restarted in the last 5 minutes. Wait, then try again.")
    if programme_running():
        return say(result="refused", detail="Sun or Circ is running. Press Stop first.")
    return lock, stamp


def restart_lights(power=False):
    held = begin("power-cycle-lights" if power else "restart-lights")
    if not held:
        return
    lock, stamp = held
    pid = server_pid()
    if pid == -1:
        return say(result="failed", detail="More than one light service is running. Ask at the CSCMS Suite (CII 7015).")
    pane, command = server_pane(pid)
    if not pane:
        return say(result="failed", detail="The light service window was not found. Ask at the CSCMS Suite (CII 7015).")
    try:
        pdu = Pdu()
        outlet_on = pdu.outlet_on(LIGHTS_OUTLET)
    except Exception:
        return say(result="failed", failed_phase="power preflight", outlet_state="unknown",
                   detail="Could not read the lights outlet on the power strip. The light service was not stopped.")
    open(stamp, "a").close()
    os.utime(stamp, None)

    phase = "stopping the light service"
    try:
        say(step="stopping", detail="Stopping the light service.")
        if pid:
            os.kill(pid, signal.SIGINT)  # the service unregisters from ROS
            deadline = time.time() + 15
            while server_pid() and time.time() < deadline:
                time.sleep(0.5)
            if server_pid():
                raise RuntimeError("The light service did not stop")

        phase = "checking which lights answer"
        missing = sorted(set(lights()) - set(answering()))
        if missing or power:
            phase = "switching the lights outlet off"
            say(step="power", detail="Turning the ceiling lights off and on at the power strip; "
                                     "the room goes dark for about a minute.")
            pdu.switch(LIGHTS_OUTLET, False)
            outlet_on = not pdu.wait(LIGHTS_OUTLET, False)
            if outlet_on:
                raise RuntimeError("Lights outlet did not switch off")
            time.sleep(8)
            phase = "switching the lights outlet back on"
            outlet_on = pdu.restore(LIGHTS_OUTLET)
            if not outlet_on:
                raise RuntimeError("The lights outlet did not switch back on")
            phase = "waiting for lights to answer"
            deadline = time.time() + 180
            while time.time() < deadline and len(answering()) < 10:
                time.sleep(5)

        up = answering()
        if len(up) < 10:
            say(step="partial", detail="%d of 10 lights answer after restart." % len(up))
        phase = "starting the light service"
        say(step="starting", detail="Starting the light service.")
        start_light_service(pane, pid)
        phase = "reading the lights"
        say(step="checking", detail="Reading all lights twice.")
        passes = settled_readings()
    except Exception:
        outlet_on = pdu.restore(LIGHTS_OUTLET)
        service_running = False
        if not outlet_on:
            os.remove(stamp)  # the room may be dark: the button must work again at once
        else:
            try:
                if server_pid() is None:
                    start_light_service(pane, pid)
                service_running = server_pid() not in (None, -1)
            except Exception:
                pass
        outlet_state = "on" if outlet_on else "not confirmed on"
        return say(result="failed", failed_phase=phase, outlet_state=outlet_state,
                   service_running=service_running,
                   detail="Restart failed while %s. Lights outlet: %s. %s" %
                   (phase, outlet_state, "The light service is running." if service_running else
                    "The light service could not be confirmed. Ask at the CSCMS Suite (CII 7015)."))

    if len(up) == 10 and passes and passes[0] == passes[1]:
        return say(result="done", lights_answering=10, power_cycled=bool(missing or power),
                   detail="Lights restarted; all 10 answer.")
    return say(result="partial", lights_answering=len(up), power_cycled=bool(missing or power),
               detail="Light service restarted; %d of 10 lights answer." % len(up))


def in_use():
    """Why the room's software must not be stopped now, or None."""
    code, output = run("tmux list-sessions -F '#{session_name} #{session_attached}'", 5)
    unclear = "Could not check whether the room is in use. Nothing was stopped. Ask at the CSCMS Suite (CII 7015)."
    if code == 124:
        return unclear
    sessions = dict(line.split() for line in output.splitlines() if len(line.split()) == 2)
    if code == 0 and (set(sessions) - SESSIONS or any(v != "0" for v in sessions.values())):
        return "Someone else is using the room computer's terminals. Ask at the CSCMS Suite (CII 7015)."
    code, output = run(ROS + "rosnode list", 15)
    if code == 124 or code and port_open(11311):  # no answer although ROS runs
        return unclear
    if code == 0:
        others = [n for n in output.split() if n not in NODES and not n.startswith("/scr_panel_lights")]
        if others:
            return "Other room software is connected (%s). Ask at the CSCMS Suite (CII 7015)." % ", ".join(others[:3])
    return None


def restart_services():
    held = begin("restart-services")
    if not held:
        return
    lock, stamp = held
    # Everything is checked before stopping anything: nobody may be there to fix a failed start.
    reason = in_use()
    if reason:
        return say(result="refused", detail=reason)
    if run("bash -ic 'python -c \"import libtmux\"'", 20)[0] != 0:
        return say(result="failed", detail="The room start scripts cannot run. Nothing was stopped. Ask at the CSCMS Suite (CII 7015).")
    open(stamp, "a").close()
    os.utime(stamp, None)

    say(step="stopping", detail="Stopping the room software. Lights stay as they are.")
    run("tmux kill-server", 10)
    deadline = time.time() + 20
    while time.time() < deadline and (port_open(11311) or server_pid() is not None):
        time.sleep(1)
    if server_pid() is not None:  # never two light services
        return say(result="failed", detail="The light service did not stop, so nothing was started. Ask at the CSCMS Suite (CII 7015).")
    say(step="starting", detail="Starting the light, blind and sensor services.")
    run(START_ROS, 120)
    deadline = time.time() + 60
    while time.time() < deadline and server_pid() in (None, -1):
        time.sleep(2)
    time.sleep(5)  # the start script ends before every node has registered
    say(step="starting", detail="Starting Sun/Circ and the TV display.")
    run(START_STATUS, 120)
    deadline = time.time() + 60
    while time.time() < deadline and not port_open(5000):
        time.sleep(2)
    say(step="checking", detail="Reading all lights twice.")
    passes = settled_readings()
    up = {"ROS": port_open(11311), "light service": server_pid() not in (None, -1),
          "Sun/Circ and TV display": port_open(5000)}
    down = [name for name, ok in sorted(up.items()) if not ok]
    if down or not (passes and passes[0] == passes[1]):
        return say(result="partial", detail="Room software restarted, but %s. Ask at the CSCMS Suite (CII 7015)." %
                   (", ".join(down) + " did not come back" if down else "not every light could be read"))
    return say(result="done", memory=memory(), detail="Room software restarted; all lights answer.")


def switch_outlet(name, on):
    lock = only_one()
    if not lock:
        return
    outlet = SWITCHED[name]
    label, word = SHOWN_OUTLETS[outlet], "on" if on else "off"
    pdu = Pdu()
    say(step="power", detail="Switching %s %s." % (label, word))
    if on:
        switched = pdu.restore(outlet, 20)
    else:
        try:
            pdu.switch(outlet, False)
        except Exception:
            pass  # the reply may be lost although it switched: the reading below decides
        switched = pdu.wait(outlet, False)
    say(result="done" if switched else "failed",
        detail="%s switched %s." % (label, word) if switched else
        "%s could not be confirmed %s. Press Check now in Settings, System." % (label, word))


def can_restart_computer():
    """A reboot must need nobody at the keyboard: root allows it without a password, and the
    desktop that Sun/Circ and the TV display draw on signs in by itself."""
    return (run("sudo -n -l /sbin/reboot", 5)[0] == 0
            and run("grep -rqs '^autologin-user=' /etc/lightdm", 5)[0] == 0)


def restart_computer():
    held = begin("restart-computer")
    if not held:
        return
    lock, stamp = held
    reason = in_use() or (None if can_restart_computer() else
                          "Restarting the room computer is not set up. Ask at the CSCMS Suite (CII 7015).")
    if reason:
        return say(result="refused", detail=reason)
    open(stamp, "a").close()
    os.utime(stamp, None)
    with open(os.devnull, "r+") as nothing:  # a moment later, so this answer still reaches the panel
        subprocess.Popen(["sh", "-c", "sleep 3; exec sudo -n /sbin/reboot"], close_fds=True,
                         stdin=nothing, stdout=nothing, stderr=nothing)
    say(result="done", detail="The room computer is restarting.")


VERBS = {"status": status, "restart-lights": restart_lights,
         "power-cycle-lights": lambda: restart_lights(power=True),
         "restart-services": restart_services, "restart-computer": restart_computer}
for _name in SWITCHED:
    for _word, _on in (("on", True), ("off", False)):
        VERBS["outlet-%s-%s" % (_name, _word)] = lambda name=_name, on=_on: switch_outlet(name, on)


def main():
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # keep going if the panel disconnects
    verb = (os.environ.get("SSH_ORIGINAL_COMMAND") or " ".join(sys.argv[1:])).strip()
    if verb not in VERBS:
        say(result="refused", detail="Unknown room action.")
        return 2
    try:
        VERBS[verb]()
    except Exception:  # exception text can contain power strip credentials
        say(result="failed", detail="Room action failed. Ask at the CSCMS Suite (CII 7015).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
