"""Check everything before a commit: python check.py

    python check.py                 all tests: panel, website, shared content, room actions
    python check.py tests/test_tour.py   only these tests (any pytest arguments)
    python check.py --pictures      also draw every page in the fake room (Linux, see WORKFLOWS.md)

CI runs the same command, so a green check here means a green check there.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    pictures = "--pictures" in argv
    tests = [a for a in argv if a != "--pictures"] or ["tests", "-q"]
    # Test files go in the checkout, so a locked-down system temp folder never breaks the check.
    scratch = ["--basetemp", os.path.join(ROOT, ".check-tmp")]
    steps = [("Tests", [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"] + scratch + tests)]
    if pictures:
        steps.append(("Pictures", [sys.executable, os.path.join("app", "fake_room.py"), "--pictures", "check-pictures"]))
    for name, command in steps:
        print("== %s: %s" % (name, " ".join(command)), flush=True)
        if subprocess.call(command, cwd=ROOT) != 0:
            print("== %s FAILED" % name)
            return 1
    print("== All checks passed" + (" · pictures in check-pictures/" if pictures else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
