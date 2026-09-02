"""
Shared MAVLink helpers for the G.H.O.S.T. bench tools.

The predecessor project duplicated device discovery and parameter reads across
three scripts; they live here once instead.

Nothing in this module sends a command that can move a motor.
"""
import glob
import struct
import sys
import time

try:
    from pymavlink import mavutil
    from serial import SerialException
except ImportError:  # pragma: no cover - environment guard
    sys.exit("pymavlink is not installed. Run: bash setup.sh, then use ./venv/bin/python")

import portinfo


def _patch_pymavlink_instance_bug():
    """Work around a crash in pymavlink 2.4.x's multi-instance message handling.

    mavutil.add_message() stores a message with no instance value via a path
    that never creates the _instances dict. If a later message of the SAME type
    does carry an instance value, it takes the other branch and indexes into
    that missing dict:

        messages[mtype]._instances[instance_value] = msg
        TypeError: 'NoneType' object does not support item assignment

    PX4 emits such messages -- ESC_STATUS and BATTERY_STATUS among them -- so
    any long-running read can hit this. Create the dict before handing off.
    """
    original = mavutil.add_message

    def add_message(messages, mtype, msg):
        existing = messages.get(mtype)
        if existing is not None and getattr(existing, "_instances", None) is None:
            field = getattr(msg, "_instance_field", None)
            if field is not None and getattr(msg, field, None) is not None:
                existing._instances = {}
        return original(messages, mtype, msg)

    mavutil.add_message = add_message


_patch_pymavlink_instance_bug()

# Terminal markers, shared so every tool reads the same way.
OK = "\033[92m[ OK ]\033[0m"
BAD = "\033[91m[FAIL]\033[0m"
INF = "\033[94m[INFO]\033[0m"
WRN = "\033[93m[WARN]\033[0m"

# PX4 v1.14+ removed the MPU6000 driver, which is the IMU on a Pixhawk 2.4.8.
# Anything at or above this refuses to run on our board.
MAX_SUPPORTED_FW = (1, 13)
EXPECTED_AUTOSTART = 4001  # Generic Quadcopter (Quad X)


def find_fc(default=None):
    """Locate the flight controller across Linux and macOS.

    Linux exposes the board as /dev/ttyACM*, which renumbers on replug and
    whenever a second USB serial device appears; /dev/serial/by-id/ does not,
    so it is tried first.

    macOS names it /dev/cu.usbmodem*. Prefer cu.* over tty.* — opening the
    tty.* callin device blocks waiting for DTR, so a script using it appears
    to hang rather than connect.
    """
    for pattern in ("/dev/serial/by-id/*PX4*", "/dev/serial/by-id/*FMU*"):
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    for pattern in ("/dev/ttyACM*", "/dev/cu.usbmodem*"):
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    # No invented fallback path: handing back a device that does not exist
    # turns "nothing is plugged in" into a confusing ENOENT for a name the
    # user has never seen. None means "nothing found", and connect() says so.
    return default


def _handshake(master, timeout):
    """Announce ourselves as a GCS, then wait for the VEHICLE's heartbeat.

    PX4 v1.13+ keeps the USB port silent until it hears MAVLink from the host.
    Skipping this is why a perfectly healthy board looks dead.

    Deliberately not mavutil.wait_heartbeat(): that matches the first heartbeat
    from anyone. On a QGC MAVLink-forwarded UDP link, QGC emits its own
    heartbeat (system 255, MAV_TYPE_GCS) alongside the vehicle's, and latching
    onto it aims every later param request at QGC — which answers none of them.
    The symptom is a clean connection where every read returns None.
    """
    master.mav.heartbeat_send(
        mavutil.mavlink.MAV_TYPE_GCS, mavutil.mavlink.MAV_AUTOPILOT_INVALID, 0, 0, 0)

    deadline = time.time() + timeout
    while time.time() < deadline:
        hb = master.recv_match(type="HEARTBEAT", blocking=True, timeout=1)
        if hb is None:
            continue
        if (hb.type == mavutil.mavlink.MAV_TYPE_GCS
                or hb.autopilot == mavutil.mavlink.MAV_AUTOPILOT_INVALID):
            continue  # another ground station, not the aircraft
        master.target_system = hb.get_srcSystem()
        master.target_component = hb.get_srcComponent()
        return hb
    return None


def connect(device="auto", baud=115200, timeout=10, retry=True):
    """Open the link and wait for a heartbeat, or exit with a useful message."""
    dev = find_fc() if device == "auto" else device
    if not dev:
        print(f"{BAD} No flight controller found on any serial port.")
        print("      Plug the Pixhawk in over USB and give PX4 ~30s to boot.")
        print("      If it was working a moment ago, the USB link dropped:")
        print("      reseat both ends, and prefer a direct port over a hub.")
        print("      A charge-only cable enumerates nothing at all.")
        print("      See docs/00-VERIFY.md")
        sys.exit(1)
    print(f"{INF} Connecting to {dev} @ {baud} baud ...")
    try:
        master = mavutil.mavlink_connection(dev, baud=baud)
    except Exception as exc:
        print(f"{BAD} Could not open {dev}: {exc}")
        # "Resource busy" is a port conflict, not a missing board. Say so before
        # sending anyone off to check their USB cable.
        conflict = portinfo.describe(dev)
        if conflict:
            print(f"      {conflict}")
            print("      Only one program can own the port. Quit that one.")
            print("      (QGC MAVLink forwarding does NOT help here: it is one-way,")
            print("       so it cannot read or write parameters.)")
            print("      See docs/00-VERIFY.md")
        elif sys.platform == "darwin":
            print("      Pixhawk plugged in? Check: ls /dev/cu.usbmodem*")
            print("      Nothing listed usually means a charge-only USB cable.")
            print("      See docs/01-QGROUNDCONTROL.md")
        else:
            print("      Pixhawk plugged in? In the 'dialout' group?")
            print("      See docs/01-QGROUNDCONTROL.md")
        sys.exit(1)

    # macOS lets a second process open a cu.* device that is already in use, so
    # a port conflict does NOT fail at open() the way it does on Linux — it
    # fails on the first read, as SerialException ("device reports readiness to
    # read but returned no data"). A re-enumerating board or a marginal cable
    # raise the same thing, so retry once before blaming anything.
    try:
        hb = _handshake(master, timeout)
    except (SerialException, OSError) as exc:
        master.close()
        if retry:
            print(f"{WRN} Serial read failed: {exc}")
            print(f"{WRN} Retrying once ...")
            time.sleep(2)
            return connect(device, baud, timeout, retry=False)

        print(f"{BAD} Lost the serial link to {dev}: {exc}")
        conflict = portinfo.describe(dev)
        if conflict:
            print(f"      {conflict}")
            print("      Only one program can own the port. Quit that one.")
            print("      (QGC MAVLink forwarding is one-way — telemetry only.)")
        else:
            print("      Nothing else holds the port, so this is the board or the cable.")
            print("      Unplug, replug, wait ~30s for PX4 to boot, and prefer a direct")
            print("      USB port over a hub. A marginal cable fails exactly like this.")
        print("      See docs/00-VERIFY.md")
        sys.exit(1)

    if hb is None:
        print(f"{BAD} No heartbeat within {timeout}s.")
        print("      Give PX4 ~30s after plugging in, and close QGroundControl —")
        print("      only one program can own the serial port.")
        conflict = portinfo.describe(dev)
        if conflict:
            print(f"      {conflict}")
        sys.exit(1)
    return master, hb


def probe_two_way(master, timeout=4.0):
    """True if the vehicle answers a request, i.e. the link carries our traffic.

    QGroundControl's MAVLink forwarding (5.x) is one-way: it fires telemetry at
    the UDP port but relays nothing back to the vehicle. Streamed messages keep
    arriving, so the link looks healthy, while every request-and-response
    exchange -- which includes reading a parameter -- times out silently.
    """
    master.mav.param_request_read_send(
        master.target_system, master.target_component, b"SYS_AUTOSTART", -1)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if master.recv_match(type="PARAM_VALUE", blocking=True, timeout=1):
            return True
    return False


def require_two_way(master, dev):
    """Exit with an explanation if the link cannot carry requests."""
    if probe_two_way(master):
        return
    print(f"{BAD} This link is receive-only — the vehicle gets nothing we send.")
    if str(dev).startswith(("udp", "tcp")):
        print("      QGroundControl's MAVLink forwarding only sends telemetry OUT.")
        print("      It cannot read or write parameters. Quit QGroundControl and")
        print("      connect over USB instead:  --device auto")
    else:
        print("      Something is consuming our transmissions. Check for a second")
        print("      program on this port, and see docs/00-VERIFY.md")
    sys.exit(1)


def read_param(master, name, timeout=3.0):
    """Read one parameter, decoding PX4's byte-wise integer packing."""
    master.mav.param_request_read_send(
        master.target_system, master.target_component, name.encode(), -1)
    deadline = time.time() + timeout
    while time.time() < deadline:
        p = master.recv_match(type="PARAM_VALUE", blocking=True, timeout=1)
        if p and p.param_id.strip("\x00") == name:
            if p.param_type in (mavutil.mavlink.MAV_PARAM_TYPE_INT32,
                                mavutil.mavlink.MAV_PARAM_TYPE_UINT32):
                # PX4 packs int params into the float field byte-for-byte.
                return struct.unpack("<i", struct.pack("<f", p.param_value))[0]
            return round(p.param_value, 4)
    return None


def decode_fw_version(version_int):
    """Decode FLIGHT_SW_VERSION from AUTOPILOT_VERSION into (major, minor, patch)."""
    return ((version_int >> 24) & 0xFF,
            (version_int >> 16) & 0xFF,
            (version_int >> 8) & 0xFF)


def firmware_warning(major, minor):
    """Return a warning string if this firmware cannot run on a Pixhawk 2.4.8."""
    if (major, minor) > MAX_SUPPORTED_FW:
        return (f"PX4 {major}.{minor} removed the MPU6000 driver used by the "
                f"Pixhawk 2.4.8. Reflash v1.13.3 — see docs/02-PIXHAWK-SETUP.md")
    return None
