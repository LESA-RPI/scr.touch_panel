"""Check everything before a commit: python check.py

    python check.py                      all tests: panel, website, shared content, room actions
    python check.py tests/test_tour.py   only these tests (any pytest arguments)
    python check.py pictures             draw every page of the panel into panel-pictures/
    python check.py poke                 tap at random while the pretend room breaks; it must recover
    python check.py website              open every website page in Chrome, press its buttons, draw website-pictures/

Pictures and poke use the pretend room, so they need Linux with a display; website needs Chrome and
Node 22 (see WORKFLOWS.md). CI runs all four side by side, so a green check here means a green check there.
"""
import glob
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
WALKS = {"pictures": ["walk.py", "pictures", "panel-pictures"], "poke": ["walk.py", "poke"],
         "website": ["website.py", "website-pictures"]}
# Test files go in the checkout, so a locked-down system temp folder never breaks the check.
TEMPORARY = os.path.join(ROOT, ".check-tmp")
PYTEST = [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "--basetemp"]


def everything():
    """Deal the test files over the processor's cores; only what needs reading is printed."""
    files = sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py")), key=os.path.getsize, reverse=True)
    count = min(8, os.cpu_count() or 2)
    shutil.rmtree(TEMPORARY, ignore_errors=True)
    os.makedirs(TEMPORARY)
    runs = [subprocess.Popen(PYTEST + [os.path.join(TEMPORARY, str(n))] + files[n::count], cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
            for n in range(count)]
    for run in runs:
        text = run.communicate()[0]
        print(text if run.returncode else text.splitlines()[-1])
    return any(run.returncode for run in runs)


def main(argv):
    if not argv:
        failed = everything()
    elif argv[0] in WALKS:
        script, *arguments = WALKS[argv[0]]
        failed = subprocess.call([sys.executable, os.path.join("tests", script)] + arguments + argv[1:], cwd=ROOT)
    else:
        failed = subprocess.call(PYTEST + [TEMPORARY] + argv, cwd=ROOT)
    print("== FAILED" if failed else "== Passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
