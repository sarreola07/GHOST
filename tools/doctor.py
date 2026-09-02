#!/usr/bin/env python3
"""
G.H.O.S.T. — environment doctor.

The one command that answers "is this machine ready to work on the drone?"
Run it first on a new machine, and again whenever something that used to work
stops working.

    python3 tools/doctor.py               # host, ground station, link, board
    python3 tools/doctor.py --no-board    # skip the board, check the laptop only
    python3 tools/doctor.py --udp         # reach the board through QGroundControl's
                                          # MAVLink forwarding, leaving QGC running

Deliberately runnable by the SYSTEM python with no dependencies installed: this
is the tool you run on a fresh machine to be told that the venv does not exist
yet. Anything that needs pymavlink is delegated to the other tools in this
directory, which run under ./venv.

Read-only. Nothing here changes a parameter, and nothing arms.
"""
import argparse
import glob
import os
import platform
import plistlib
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portinfo  # noqa: E402  (stdlib-only; shared with mavlink_common)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Duplicated from mavlink_common rather than imported: that module imports
# pymavlink at load time and exits if it is missing, which is precisely the
# condition this tool exists to report.
OK = "\033[92m[ OK ]\033[0m"
BAD = "\033[91m[FAIL]\033[0m"
INF = "\033[94m[INFO]\033[0m"
WRN = "\033[93m[WARN]\033[0m"

# Mirrors find_fc() in mavlink_common.py — by-id first because it survives a
# replug, cu.* on macOS because tty.* blocks on open.
SERIAL_PATTERNS = ("/dev/serial/by-id/*PX4*", "/dev/serial/by-id/*FMU*",
                   "/dev/ttyACM*", "/dev/cu.usbmodem*")

# QGC's default MAVLink forwarding target. Application Settings -> TELEMETRY ->
# MAVLink Forwarding -> Enable sends a copy of the link here, which lets these
# tools read the board without taking the serial port away from QGC. QGC 5.x
# defaults the host box to localhost:14445; match whatever it actually shows.
QGC_FORWARD = "udpin:127.0.0.1:14445"

SECTIONS = []


def section(title):
    """Register a section. A future phase's checks are one decorated function."""
    def wrap(fn):
        SECTIONS.append((title, fn))
        return fn
    return wrap


class Report:
    """Counts outcomes so the exit code and the closing summary agree."""

    def __init__(self):
        self.failed = []
        self.warned = []

    def ok(self, msg):
        print(f"  {OK} {msg}")

    def info(self, msg):
        print(f"  {INF} {msg}")

    def warn(self, msg, *hints):
        print(f"  {WRN} {msg}")
        for hint in hints:
            print(f"        {hint}")
        self.warned.append(msg)

    def bad(self, msg, *hints):
        print(f"  {BAD} {msg}")
        for hint in hints:
            print(f"        {hint}")
        self.failed.append(msg)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def venv_python():
    """Path to the venv interpreter, or None if setup.sh has not been run."""
    for parts in (("venv", "bin", "python"), ("venv", "Scripts", "python.exe")):
        path = os.path.join(REPO, *parts)
        if os.path.exists(path):
            return path
    return None


def find_qgc():
    """Return (path, version) for QGroundControl, or (None, None)."""
    system = platform.system()
    if system == "Darwin":
        for base in ("/Applications", os.path.expanduser("~/Applications")):
            app = os.path.join(base, "QGroundControl.app")
            if os.path.isdir(app):
                info = os.path.join(app, "Contents", "Info.plist")
                try:
                    with open(info, "rb") as fh:
                        return app, plistlib.load(fh).get("CFBundleShortVersionString")
                except Exception:
                    return app, None
    elif system == "Linux":
        for pattern in (os.path.expanduser("~/qgc/*.AppImage"),
                        os.path.expanduser("~/Applications/*QGroundControl*.AppImage"),
                        os.path.expanduser("~/Downloads/*QGroundControl*.AppImage")):
            matches = sorted(glob.glob(pattern))
            if matches:
                return matches[0], None
        found = shutil.which("QGroundControl") or shutil.which("qgroundcontrol")
        if found:
            return found, None
    elif system == "Windows":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            path = os.path.join(base, "QGroundControl", "QGroundControl.exe")
            if os.path.exists(path):
                return path, None
    return None, None


def pids_matching(pattern):
    """PIDs whose command line matches pattern, or None where pgrep is absent."""
    if not shutil.which("pgrep"):
        return None
    out = subprocess.run(["pgrep", "-f", pattern],
                         capture_output=True, text=True)
    return [p for p in out.stdout.split() if p.strip()]


def find_serial():
    """First flight-controller-looking serial device, or None."""
    for pattern in SERIAL_PATTERNS:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    return None


# --------------------------------------------------------------------------
# sections
# --------------------------------------------------------------------------

@section("Host")
def check_host(rep, ctx):
    rep.info(f"{platform.system()} {platform.release()}  ({platform.machine()})")
    if sys.version_info[:2] >= (3, 8):
        rep.ok(f"Python {platform.python_version()}")
    else:
        rep.bad(f"Python {platform.python_version()} is too old",
                "pymavlink needs Python 3.8 or newer.")


@section("Python environment")
def check_python_env(rep, ctx):
    python = venv_python()
    ctx["venv_python"] = python
    if not python:
        rep.bad("./venv does not exist",
                "Run: bash setup.sh")
        return
    rep.ok(f"venv present ({os.path.relpath(python, REPO)})")

    probe = "import pymavlink, serial; print(pymavlink.__version__, serial.__version__)"
    try:
        out = subprocess.run([python, "-c", probe],
                             capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        rep.bad("timed out importing pymavlink")
        return
    if out.returncode == 0:
        mav, ser = out.stdout.split()
        rep.ok(f"pymavlink {mav}")
        rep.ok(f"pyserial  {ser}")
    else:
        rep.bad("pymavlink or pyserial is missing from the venv",
                "Run: ./venv/bin/pip install -r requirements.txt")


@section("Ground station")
def check_ground_station(rep, ctx):
    path, version = find_qgc()
    if path:
        rep.ok(f"QGroundControl installed{f' (v{version})' if version else ''}")
        rep.info(path)
    else:
        rep.bad("QGroundControl not found",
                "See docs/01-QGROUNDCONTROL.md")

    running = pids_matching("[Qq]round[Cc]ontrol|QGroundControl")
    ctx["qgc_pids"] = running
    if running is None:
        rep.info("cannot tell whether QGC is running on this platform")
    elif running:
        rep.info(f"QGC is running (pid {', '.join(running)})")
    else:
        rep.info("QGC is not running")


@section("Serial link")
def check_serial(rep, ctx):
    device = find_serial()
    ctx["serial_device"] = device
    if not device:
        rep.bad("no flight controller found on any serial port",
                "Plug the Pixhawk into USB and wait ~30s for PX4 to boot.",
                "Nothing listed is usually a CHARGE-ONLY USB cable.",
                "Check by hand: ls -l /dev/cu.usbmodem*  (macOS)")
        ctx["port_blocked"] = False
        return
    rep.ok(f"flight controller at {device}")

    if platform.system() == "Darwin" and "/tty." in device:
        rep.warn("that is the tty.* callin device — it blocks on open",
                 "The cu.* device is the one to use. See docs/01-QGROUNDCONTROL.md §1.4")

    owners = portinfo.owners(device)
    if owners is None:
        rep.info("lsof unavailable — cannot check who owns the port")
        ctx["port_blocked"] = False
    elif owners:
        names = ", ".join(f"{name} (pid {pid})" for pid, name in owners)
        rep.warn(f"port is held by {names}",
                 "Only one program can own the serial port; the loser sees silence,",
                 "not an error. Quit it, or re-run with --udp to read the board",
                 "through QGC's MAVLink forwarding instead.")
        ctx["port_blocked"] = True
    else:
        rep.ok("port is free")
        ctx["port_blocked"] = False


@section("Flight controller")
def check_board(rep, ctx):
    if ctx["skip_board"]:
        rep.info("skipped (--no-board)")
        return

    python = ctx.get("venv_python")
    if not python:
        rep.bad("no venv, so the board cannot be reached",
                "Run: bash setup.sh")
        return

    device = ctx["device"]
    if device == "auto":
        if not ctx.get("serial_device"):
            rep.bad("no serial device to talk to")
            return
        if ctx.get("port_blocked"):
            rep.bad("serial port is owned by another program",
                    "Quit QGroundControl and re-run, or use --udp.")
            return
    else:
        rep.info(f"using {device}")

    print()
    proc = subprocess.run(
        [python, os.path.join(REPO, "tools", "check_pixhawk.py"), "--device", device],
        capture_output=True, text=True)
    for line in (proc.stdout + proc.stderr).splitlines():
        print(f"    {line}")
    print()

    if proc.returncode == 0:
        rep.ok("check_pixhawk.py passed")
    else:
        rep.bad("check_pixhawk.py reported problems (see above)")


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Verify the G.H.O.S.T. bench environment end to end")
    ap.add_argument("--no-board", action="store_true",
                    help="check the laptop only; do not talk to the Pixhawk")
    ap.add_argument("--udp", action="store_true",
                    help=f"reach the board via QGC MAVLink forwarding ({QGC_FORWARD})")
    ap.add_argument("--device", default=None,
                    help="explicit device, overriding auto-discovery and --udp")
    args = ap.parse_args()

    device = args.device or (QGC_FORWARD if args.udp else "auto")
    ctx = {"skip_board": args.no_board, "device": device}

    print("G.H.O.S.T. environment doctor — read-only, nothing is changed.")

    rep = Report()
    for title, fn in SECTIONS:
        print(f"\n=== {title} ===")
        fn(rep, ctx)

    print("\n=== Summary ===")
    if rep.failed:
        for msg in rep.failed:
            print(f"  {BAD} {msg}")
    if rep.warned:
        for msg in rep.warned:
            print(f"  {WRN} {msg}")
    if not rep.failed and not rep.warned:
        print(f"  {OK} everything checked out.")
    elif not rep.failed:
        print(f"\n  {OK} nothing blocking — the warnings above are worth a look.")

    sys.exit(1 if rep.failed else 0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
