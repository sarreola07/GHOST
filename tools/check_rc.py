#!/usr/bin/env python3
"""
G.H.O.S.T. — FlySky FS-i6X pre-flight check.

Shows live stick values from the Pixhawk so you can confirm every channel is
mapped and moving the right way BEFORE you fly, and audits the channel map
against what this build expects (six PPM channels, kill switch on 6).

    ./venv/bin/python tools/check_rc.py
    ./venv/bin/python tools/check_rc.py --seconds 60    # long run, for failsafe testing

Read-only: sends no commands, never arms. Close QGroundControl first — only one
program can own the serial port.
"""
import argparse
import sys
import time

from mavlink_common import OK, BAD, INF, WRN, connect, read_param
from pymavlink import mavutil

# What this build expects, from docs/03-RADIO-FS-I6X.md §3.5.
EXPECTED = {
    "RC_MAP_ROLL": (1, "roll", True),
    "RC_MAP_PITCH": (2, "pitch", True),
    "RC_MAP_THROTTLE": (3, "throttle", True),
    "RC_MAP_YAW": (4, "yaw", True),
    "RC_MAP_FLTMODE": (5, "flight mode (SwC)", True),
    "RC_MAP_KILL_SW": (6, "KILL switch (SwD)", True),
}
# Mapped by the predecessor's radio, deliberately unassigned here: only six PPM
# channels exist, and the kill switch is worth more than either of these.
OPTIONAL = {
    "RC_MAP_ARM_SW": "arm switch",
    "RC_MAP_RETURN_SW": "return/RTL switch",
}
RC_IN_MODE = {0: "RC only", 1: "joystick only", 2: "both",
              3: "keep first", 4: "sticks DISABLED"}


def valid(value):
    """True if this looks like a real PWM value.

    MAVLink reports an unknown channel as UINT16_MAX (65535), and PX4 sends 0
    for channels the receiver is not driving. Neither is a stick position.
    """
    return bool(value) and 500 <= value <= 2500


def bar(value, width=20):
    """Render a 1000..2000 us channel value as a small ASCII bar."""
    if not valid(value):
        return "-" * width
    frac = max(0.0, min(1.0, (value - 1000) / 1000.0))
    filled = int(frac * width)
    return "#" * filled + "." * (width - filled)


def rc_healthy(master):
    """True/False from SYS_STATUS's RC receiver health bit, None if no message."""
    status = master.recv_match(type="SYS_STATUS", blocking=True, timeout=3)
    if status is None:
        return None
    bit = mavutil.mavlink.MAV_SYS_STATUS_SENSOR_RC_RECEIVER
    return bool(status.onboard_control_sensors_enabled & bit
                and status.onboard_control_sensors_health & bit)


def main():
    ap = argparse.ArgumentParser(description="FS-i6X pre-flight check")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seconds", type=int, default=30,
                    help="how long to show live sticks (default: 30)")
    args = ap.parse_args()

    master, _ = connect(args.device, args.baud)
    print(f"{OK} Connected (system {master.target_system})\n")

    # --- 1. link health ---
    healthy = rc_healthy(master)
    if healthy:
        print(f"{OK} RC receiver healthy — transmitter is on and bound")
    else:
        print(f"{BAD} RC receiver NOT healthy")
        print(f"      Transmitter off, receiver unbound, or PPM output never enabled.")
        print(f"      PX4 cannot read i-BUS — see docs/03-RADIO-FS-I6X.md §3.1 and §3.3")

    # --- 2. input mode ---
    in_mode = read_param(master, "COM_RC_IN_MODE")
    mark = OK if in_mode == 0 else WRN
    print(f"{mark} COM_RC_IN_MODE = {in_mode} ({RC_IN_MODE.get(in_mode, '?')})")
    if in_mode == 4:
        print(f"{BAD} Stick input is disabled — RC will not fly this vehicle.")

    # --- 3. channel map ---
    print(f"\n{INF} Channel map (expected values from docs/03-RADIO-FS-I6X.md §3.5):")
    mapping = {}
    map_ok = True
    for param, (want, label, required) in EXPECTED.items():
        got = read_param(master, param)
        mapping[label] = got
        if got == want:
            print(f"  {OK} {label:22s} -> channel {got}")
        elif got:
            print(f"  {WRN} {label:22s} -> channel {got}  (expected {want})")
        else:
            print(f"  {BAD} {label:22s} -> UNASSIGNED  (expected channel {want})")
            if required:
                map_ok = False

    if not mapping.get("KILL switch (SwD)"):
        print(f"\n{BAD} No kill switch mapped. Do not arm this vehicle.")
        print(f"      QGC -> Vehicle Setup -> Flight Modes -> Emergency Kill -> channel 6.")

    for param, label in OPTIONAL.items():
        got = read_param(master, param)
        if got:
            print(f"  {WRN} {label} is on channel {got} — only 6 PPM channels exist;")
            print(f"       check this is not colliding with a stick or the kill switch.")

    # --- 4. live sticks ---
    print(f"\n{INF} Live sticks for {args.seconds}s. Move every stick to both extremes")
    print(f"{INF} and flip both switches. Throttle should read ~1000 down / ~2000 up;")
    print(f"{INF} roll, pitch and yaw should sit near 1500 centred.")
    print(f"{INF} To test the failsafe, switch the transmitter OFF partway through.\n")
    time.sleep(2)

    labels = {ch - 1: label for label, ch in mapping.items() if ch and 1 <= ch <= 8}
    seen_min, seen_max = {}, {}
    lost_link = False
    deadline = time.time() + args.seconds
    last_draw = 0.0

    while time.time() < deadline:
        msg = master.recv_match(type="RC_CHANNELS", blocking=True, timeout=1)
        if msg is None:
            continue
        channels = [getattr(msg, f"chan{i}_raw", 0) for i in range(1, 9)]
        for i, value in enumerate(channels):
            if valid(value):
                seen_min[i] = min(seen_min.get(i, value), value)
                seen_max[i] = max(seen_max.get(i, value), value)
        if not any(valid(v) for v in channels[:6]):
            lost_link = True

        if time.time() - last_draw < 0.2:
            continue
        last_draw = time.time()
        lines = [f"  ch{i+1} {v if valid(v) else '   -':>4} |{bar(v)}| {labels.get(i, '')}"
                 for i, v in enumerate(channels)]
        rssi = getattr(msg, "rssi", 255)
        print("\033[2J\033[H"
              + f"{INF} RC live (rssi {rssi})   Ctrl-C to stop early\n"
              + "\n".join(lines))

    # --- 5. summary ---
    print(f"\n{INF} Movement summary:")
    moved = 0
    for i in sorted(seen_min):
        span = seen_max[i] - seen_min[i]
        if span > 100:
            moved += 1
            print(f"  {OK} ch{i+1}: {seen_min[i]}..{seen_max[i]}  (span {span})")
        else:
            print(f"  {INF} ch{i+1}: {seen_min[i]}..{seen_max[i]}  (barely moved)")

    if moved >= 4:
        print(f"\n{OK} {moved} channels moved — sticks are reaching the flight controller.")
    else:
        print(f"\n{WRN} Fewer than 4 channels moved. Move everything and re-run, or")
        print(f"{WRN} calibrate the radio in QGroundControl.")

    # --- 6. failsafe observation ---
    final = rc_healthy(master)
    if lost_link or final is False:
        print(f"\n{OK} RC loss was detected during this run — PX4 sees the transmitter")
        print(f"     going away on its own. No RC_FAILS_THR threshold needed.")
    else:
        print(f"\n{INF} No RC loss observed. If you switched the transmitter off and the")
        print(f"{INF} channels merely froze, the receiver holds its output in failsafe —")
        print(f"{INF} configure RC_FAILS_THR. See docs/03-RADIO-FS-I6X.md §3.7")

    master.close()
    if not map_ok:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
