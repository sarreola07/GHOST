#!/usr/bin/env python3
"""
G.H.O.S.T. — Pixhawk 2.4.8 connection check.

Confirms the MAVLink link, the firmware version, basic telemetry, and that the
board is configured as a quadcopter. Read-only: sends no command that can move
a motor, and never arms.

    ./venv/bin/python tools/check_pixhawk.py
    ./venv/bin/python tools/check_pixhawk.py --device /dev/ttyTHS1 --baud 921600

Exit code 0 when everything passes, 1 otherwise.
"""
import argparse
import math
import sys
import time

from mavlink_common import (
    OK, BAD, INF, WRN, EXPECTED_AUTOSTART,
    connect, read_param, decode_fw_version, firmware_warning,
)
from pymavlink import mavutil

FIX_TYPES = {0: "no GPS", 1: "no fix", 2: "2D fix", 3: "3D fix",
             4: "DGPS", 5: "RTK float", 6: "RTK fixed"}


def main():
    ap = argparse.ArgumentParser(description="Check the MAVLink link to the Pixhawk")
    ap.add_argument("--device", default="auto",
                    help="serial device, or 'auto' to find it by-id (default: auto)")
    ap.add_argument("--baud", type=int, default=115200,
                    help="baud rate; ignored on USB CDC (default: 115200)")
    ap.add_argument("--timeout", type=int, default=10,
                    help="seconds to wait for the first heartbeat")
    args = ap.parse_args()

    results = []

    def record(name, passed):
        results.append((name, passed))

    master, hb = connect(args.device, args.baud, args.timeout)
    record("Serial port opened", True)

    # --- 1. heartbeat ---
    autopilot = mavutil.mavlink.enums["MAV_AUTOPILOT"][hb.autopilot].name
    vehicle = mavutil.mavlink.enums["MAV_TYPE"][hb.type].name
    armed = bool(hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
    print(f"{OK} Heartbeat from system {master.target_system} "
          f"component {master.target_component}")
    print(f"{INF}   Autopilot: {autopilot}   Vehicle type: {vehicle}")
    print(f"{INF}   Armed: {armed}")
    record("Heartbeat received", True)

    # This build is a quad. A hexa reading means the airframe is still on a
    # 6xxx preset — the predecessor's F550 value, most likely.
    if hb.type == mavutil.mavlink.MAV_TYPE_QUADROTOR:
        print(f"{OK} Vehicle is a QUADROTOR")
        record("Vehicle type is quadrotor", True)
    else:
        print(f"{BAD} Expected MAV_TYPE_QUADROTOR, got {vehicle}")
        print(f"      Set the airframe to Generic Quadcopter — docs/02-PIXHAWK-SETUP.md §2.3")
        record("Vehicle type is quadrotor", False)

    # --- 2. firmware version ---
    master.mav.command_long_send(
        master.target_system, master.target_component,
        mavutil.mavlink.MAV_CMD_REQUEST_MESSAGE, 0,
        mavutil.mavlink.MAVLINK_MSG_ID_AUTOPILOT_VERSION, 0, 0, 0, 0, 0, 0)
    msg = master.recv_match(type="AUTOPILOT_VERSION", blocking=True, timeout=5)
    if msg:
        major, minor, patch = decode_fw_version(msg.flight_sw_version)
        warning = firmware_warning(major, minor)
        if warning:
            print(f"{BAD} Firmware version: {major}.{minor}.{patch}")
            print(f"      {warning}")
            record("Firmware runs on this board", False)
        else:
            print(f"{OK} Firmware version: {major}.{minor}.{patch}")
            record("Firmware version read", True)
    else:
        print(f"{BAD} No AUTOPILOT_VERSION reply (link is up, but version unknown)")
        record("Firmware version read", False)

    # --- 3. telemetry sample ---
    print(f"{INF} Listening for telemetry (5 s) ...")
    wanted = {"SYS_STATUS": None, "GPS_RAW_INT": None, "ATTITUDE": None}
    deadline = time.time() + 5
    while time.time() < deadline and None in wanted.values():
        msg = master.recv_match(type=list(wanted), blocking=True, timeout=1)
        if msg and wanted.get(msg.get_type()) is None:
            wanted[msg.get_type()] = msg

    status = wanted["SYS_STATUS"]
    if status:
        volts = status.voltage_battery / 1000.0
        note = "  (no battery / USB power only)" if volts < 1 else ""
        print(f"{OK} Battery: {volts:.2f} V{note}")
        record("SYS_STATUS (battery)", True)
    else:
        print(f"{BAD} No SYS_STATUS message received")
        record("SYS_STATUS (battery)", False)

    gps = wanted["GPS_RAW_INT"]
    if gps:
        mark = OK if gps.fix_type >= 3 else WRN
        print(f"{mark} GPS: {FIX_TYPES.get(gps.fix_type, gps.fix_type)}, "
              f"satellites: {gps.satellites_visible}")
        record("GPS_RAW_INT", True)
    else:
        print(f"{INF} No GPS_RAW_INT (normal if no GPS module is connected)")
        record("GPS_RAW_INT", None)

    att = wanted["ATTITUDE"]
    if att:
        print(f"{OK} Attitude: roll {math.degrees(att.roll):+.1f}°  "
              f"pitch {math.degrees(att.pitch):+.1f}°  "
              f"yaw {math.degrees(att.yaw):+.1f}°")
        record("ATTITUDE (IMU alive)", True)
    else:
        print(f"{BAD} No ATTITUDE message received — IMU not reporting")
        record("ATTITUDE (IMU alive)", False)

    # --- 4. parameter read, which also proves two-way comms ---
    autostart = read_param(master, "SYS_AUTOSTART")
    if autostart is None:
        print(f"{BAD} Parameter read failed — no two-way communication")
        record("Parameter read (two-way link)", False)
    elif autostart == EXPECTED_AUTOSTART:
        print(f"{OK} SYS_AUTOSTART = {autostart} (Generic Quadcopter)")
        record("Airframe is Generic Quadcopter", True)
    else:
        print(f"{BAD} SYS_AUTOSTART = {autostart}, expected {EXPECTED_AUTOSTART}")
        if autostart == 6001:
            print(f"      6001 is the predecessor's DJI F550 hexa — wrong frame.")
        print(f"      See docs/02-PIXHAWK-SETUP.md §2.3")
        record("Airframe is Generic Quadcopter", False)

    cpu_max = read_param(master, "COM_CPU_MAX")
    if cpu_max is None:
        print(f"{WRN} Could not read COM_CPU_MAX")
    elif cpu_max == -1:
        print(f"{OK} COM_CPU_MAX = -1 (FMUv2 CPU-load check disabled)")
    else:
        print(f"{WRN} COM_CPU_MAX = {cpu_max} — on FMUv2 this board reports no CPU")
        print(f"      load, so preflight will fail with 'No CPU load information'.")
        print(f"      Set it to -1. See params/ghost-f450-baseline.md")

    master.close()

    # --- summary ---
    print("\n=== Summary ===")
    failed = False
    for name, passed in results:
        mark = OK if passed else (INF if passed is None else BAD)
        print(f"  {mark} {name}")
        if passed is False:
            failed = True

    if failed:
        print("\nSome checks failed — see the messages above.")
        sys.exit(1)
    print("\nThe laptop can talk to the Pixhawk and the board is set up as a quad. ✅")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
