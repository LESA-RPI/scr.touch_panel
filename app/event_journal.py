"""The panel's own log: one line of JSON per event."""

import contextlib
import os
import queue
import sys
import threading


class EventJournal:
    """A thread of its own writes it, so a slow card never holds up the screen; a failing one costs only the log."""

    def __init__(self, path):
        self.path, self.error = path, None
        self.lines, self.done = queue.SimpleQueue(), threading.Event()
        threading.Thread(target=self._run, name="scr-panel-journal", daemon=True).start()

    def append(self, line):
        if not self.done.is_set():
            self.lines.put(line)

    def close(self):
        self.lines.put(None)

    def _run(self):
        try:
            with (open(self.path, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600))
                  if self.path else contextlib.nullcontext(sys.stdout)) as stream:
                for line in iter(self.lines.get, None):
                    stream.write(line)
                    stream.flush()
        except Exception as error:
            if self.path:
                self.error = str(error) or "The log cannot be written"
        finally:
            self.done.set()
