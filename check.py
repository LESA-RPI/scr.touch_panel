"""Check everything before a commit: python check.py

    python check.py                      all tests: panel, website, shared content, room actions
    python check.py tests/test_tour.py   only these tests (any pytest arguments)
    python check.py pictures             draw every page of the panel into check-pictures/
    python check.py poke                 tap at random while the pretend room breaks; it must recover
    python check.py website              open every website page in Chrome, press its buttons, draw website-pictures/

Pictures and poke use the pretend room, so they need Linux with a display; website needs Chrome and
Node 22 (see WORKFLOWS.md). CI runs all four side by side, so a green check here means a green check there.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
WALKS = {"pictures": ["walk.py", "pictures", "panel-pictures"], "poke": ["walk.py", "poke"],
         "website": ["website.py", "website-pictures"]}


def main(argv):
    if argv and argv[0] in WALKS:
        command = [sys.executable, os.path.join("tests", WALKS[argv[0]][0])] + WALKS[argv[0]][1:] + argv[1:]
    else:
        # Test files go in the checkout, so a locked-down system temp folder never breaks the check.
        command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--basetemp",
                   os.path.join(ROOT, ".check-tmp")] + (argv or ["tests", "-q"])
    failed = subprocess.call(command, cwd=ROOT)
    print("== FAILED" if failed else "== Passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
