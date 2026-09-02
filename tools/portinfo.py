"""
Who owns a serial port.

Standard library only, on purpose. Both mavlink_common.py (which needs
pymavlink) and doctor.py (which must run *before* pymavlink is installed)
import this, so it can depend on neither.
"""
import os
import shutil
import subprocess


def owners(device):
    """Processes holding `device`.

    Returns [(pid, name), ...], [] when the port is free, or None when we
    cannot tell (no lsof, or a non-file device string such as a UDP endpoint).
    """
    if not device or not os.path.exists(device):
        return None
    if not shutil.which("lsof"):
        return None
    try:
        out = subprocess.run(["lsof", "-t", device],
                             capture_output=True, text=True, timeout=10)
    except (subprocess.TimeoutExpired, OSError):
        return None

    found = []
    for pid in out.stdout.split():
        try:
            name = subprocess.run(["ps", "-p", pid, "-o", "comm="],
                                  capture_output=True, text=True,
                                  timeout=5).stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            name = ""
        found.append((pid, os.path.basename(name) if name else "unknown"))
    return found


def describe(device):
    """One-line 'X is also open in: ...', or None if nothing else holds it."""
    holding = owners(device)
    if not holding:
        return None
    names = ", ".join(f"{name} (pid {pid})" for pid, name in holding)
    return f"{device} is also open in: {names}"
