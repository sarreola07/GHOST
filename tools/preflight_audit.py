#!/usr/bin/env python3
"""
G.H.O.S.T. — read-only pre-flight audit.

Reports the things that block or endanger a first flight: sensor health, compass
setup, GPS, flight-mode assignments, failsafe actions, and the baseline
parameters this build expects. Sends no commands and never arms.

    ./venv/bin/python tools/preflight_audit.py

Close QGroundControl first — only one program can own the serial port.
"""
import argparse
import sys

from mavlink_common import OK, BAD, INF, WRN, EXPECTED_AUTOSTART, connect, read_param
from pymavlink import mavutil

FLIGHT_MODES = {
    -1: "Unassigned", 0: "Manual", 1: "Altitude", 2: "Position", 3: "Mission",
    4: "Hold/Loiter", 5: "Return (RTL)", 6: "Acro", 7: "Offboard", 8: "Stabilized",
    9: "Rattitude", 10: "Takeoff", 11: "Land", 12: "Follow Me", 13: "Precision Land",
}
FAILSAFE_ACTIONS = {0: "Disabled", 1: "Hold", 2: "Return (RTL)", 3: "Land",
                    5: "Terminate", 6: "Lockdown"}
MAG_ROTATIONS = {-1: "not set", 0: "ROLL_0 (arrow forward, default)",
                 2: "YAW_90", 4: "YAW_180", 6: "YAW_270"}
GPS_FIXES = {0: "no GPS", 1: "NO FIX", 2: "2D fix", 3: "3D fix",
             4: "DGPS", 5: "RTK-float", 6: "RTK-fixed"}

# Hard failures, collected so the exit code matches what was printed. A tool
# that prints [FAIL] and exits 0 cannot gate anything.
FAILURES = []


def fail(msg, *hints):
    print(f"  {BAD} {msg}")
    for hint in hints:
        print(f"       {hint}")
    FAILURES.append(msg)


def audit_sensors(master):
    print("\n=== Sensor health (what preflight will complain about) ===")
    status = master.recv_match(type="SYS_STATUS", blocking=True, timeout=5)
    if not status:
        fail("No SYS_STATUS — cannot read sensor health")
        return
    unhealthy = []
    for bit, entry in sorted(mavutil.mavlink.enums["MAV_SYS_STATUS_SENSOR"].items()):
        if bit == 0:
            continue
        name = entry.name.replace("MAV_SYS_STATUS_SENSOR_", "").replace("MAV_SYS_STATUS_", "")
        present = status.onboard_control_sensors_present & bit
        enabled = status.onboard_control_sensors_enabled & bit
        health = status.onboard_control_sensors_health & bit
        if present and enabled and not health:
            unhealthy.append(name)
    if unhealthy:
        for name in unhealthy:
            fail(f"unhealthy sensor: {name}")
    else:
        print(f"  {OK} all enabled sensors healthy")
    print(f"  {INF} battery: {status.voltage_battery / 1000.0:.2f} V")


def audit_compass(master):
    print("\n=== Compass / magnetometer ===")
    found = 0
    for i in range(4):
        mag_id = read_param(master, f"CAL_MAG{i}_ID")
        if not mag_id:
            continue
        found += 1
        rotation = read_param(master, f"CAL_MAG{i}_ROT")
        priority = read_param(master, f"CAL_MAG{i}_PRIO")
        offset = read_param(master, f"CAL_MAG{i}_XOFF")
        calibrated = offset is not None and offset != 0.0
        kind = "external (GPS mast)" if (rotation is not None and rotation >= 0) \
            else "internal (on the FC)"
        print(f"  {INF} MAG{i}: id={mag_id}  {kind}")
        print(f"        rotation={MAG_ROTATIONS.get(rotation, rotation)}  "
              f"priority={priority}  "
              f"offsets {'present (calibrated)' if calibrated else 'ZERO -> NOT CALIBRATED'}")
    if found == 0:
        fail("No magnetometer registered — compass not detected")
    elif found > 1:
        print(f"  {WRN} {found} compasses registered. The internal one on a Pixhawk 2.4.8")
        print(f"       sits next to the power traces and is noisy. If calibration keeps")
        print(f"       failing, disable it and calibrate the GPS mast alone.")
    print(f"  {INF} SYS_HAS_MAG = {read_param(master, 'SYS_HAS_MAG')}  (1 = a compass is required)")


def audit_gps(master):
    print("\n=== GPS ===")
    gps = master.recv_match(type="GPS_RAW_INT", blocking=True, timeout=5)
    if not gps:
        print(f"  {WRN} No GPS_RAW_INT — module not connected, or not talking")
        return
    mark = OK if gps.fix_type >= 3 else WRN
    print(f"  {mark} fix: {GPS_FIXES.get(gps.fix_type, gps.fix_type)}   "
          f"satellites: {gps.satellites_visible}")
    if gps.fix_type < 3:
        print(f"  {INF} expected indoors — needs open sky (1-5 min on a cold start outside)")


def audit_flight_modes(master):
    channel = read_param(master, "RC_MAP_FLTMODE")
    print(f"\n=== Flight-mode switch (channel {channel}) ===")
    if not channel:
        fail("No mode channel mapped. Expected channel 5 (SwC).")
    stabilized_slots = []
    for slot in range(1, 7):
        mode = read_param(master, f"COM_FLTMODE{slot}")
        if mode is None:
            continue
        if mode == 8:
            stabilized_slots.append(slot)
        mark = OK if mode == 8 else INF
        print(f"  {mark} switch slot {slot}: {FLIGHT_MODES.get(mode, mode)}")
    if stabilized_slots:
        print(f"  {OK} Stabilized is on slot(s) {stabilized_slots} — the first-flight mode")
    else:
        print(f"  {WRN} No slot is set to Stabilized. Assign one in QGC")
        print(f"       (Vehicle Setup -> Flight Modes). A 3-position switch lands on")
        print(f"       slots 1, 4 and 6.")


def audit_safety(master):
    print("\n=== Safety & failsafe ===")
    kill = read_param(master, "RC_MAP_KILL_SW")
    if kill:
        print(f"  {OK} RC_MAP_KILL_SW = {kill} (kill switch mapped)")
    else:
        fail("RC_MAP_KILL_SW = 0 — NO KILL SWITCH. Do not arm.",
             "docs/03-RADIO-FS-I6X.md §3.6")

    rc_loss = read_param(master, "NAV_RCL_ACT")
    print(f"  {INF} NAV_RCL_ACT (RC loss)  = {rc_loss} -> "
          f"{FAILSAFE_ACTIONS.get(rc_loss, rc_loss)}")
    if rc_loss == 2:
        print(f"  {WRN} RC-loss action is RTL, which needs a trustworthy position estimate.")
        print(f"       Keep it on Land (3) until GPS and the compass are proven in flight.")

    datalink = read_param(master, "NAV_DLL_ACT")
    print(f"  {INF} NAV_DLL_ACT (datalink) = {datalink} -> "
          f"{FAILSAFE_ACTIONS.get(datalink, datalink)}")

    fails_thr = read_param(master, "RC_FAILS_THR")
    print(f"  {INF} RC_FAILS_THR = {fails_thr}  "
          f"({'disabled — fine if the receiver stops output on link loss' if not fails_thr else 'throttle below this = RC failsafe'})")

    breaker = read_param(master, "CBRK_IO_SAFETY")
    if breaker is None:
        print(f"  {WRN} CBRK_IO_SAFETY could not be read")
    elif breaker == 22027:
        print(f"  {WRN} CBRK_IO_SAFETY = 22027 — physical safety switch BYPASSED.")
        print(f"       Deliberate on this build (see params/ghost-f450-baseline.md),")
        print(f"       but it means nothing physical stops the motors arming.")
        print(f"       PROPS OFF for every bench session.")
    else:
        print(f"  {OK} CBRK_IO_SAFETY = {breaker} (safety switch active)")


def audit_baseline(master):
    print("\n=== Baseline parameters ===")
    autostart = read_param(master, "SYS_AUTOSTART")
    if autostart is None:
        print(f"  {WRN} SYS_AUTOSTART could not be read")
    elif autostart == EXPECTED_AUTOSTART:
        print(f"  {OK} SYS_AUTOSTART  = {autostart} (Generic Quadcopter)")
    else:
        fail(f"SYS_AUTOSTART  = {autostart}, expected {EXPECTED_AUTOSTART}")
        if autostart == 6001:
            print(f"       6001 is the predecessor's DJI F550 hexa — wrong frame.")

    cpu_max = read_param(master, "COM_CPU_MAX")
    if cpu_max is None:
        print(f"  {WRN} COM_CPU_MAX could not be read")
    elif cpu_max == -1:
        print(f"  {OK} COM_CPU_MAX    = -1 (FMUv2 CPU-load check disabled)")
    else:
        fail(f"COM_CPU_MAX = {cpu_max}, must be -1 on this board",
             "FMUv2 reports no CPU load, so preflight fails forever with",
             "'No CPU load information' and the board refuses to arm.")

    wo_gps = read_param(master, "COM_ARM_WO_GPS")
    mark = OK if wo_gps == 1 else WRN
    print(f"  {mark} COM_ARM_WO_GPS = {wo_gps}  "
          f"({'manual arming without a fix allowed' if wo_gps == 1 else 'GPS fix REQUIRED to arm'})")

    print(f"  {INF} EKF2_AID_MASK  = {read_param(master, 'EKF2_AID_MASK')}  (1 = fuse GPS)")


def main():
    ap = argparse.ArgumentParser(description="Read-only pre-flight audit")
    ap.add_argument("--device", default="auto",
                    help="serial device, 'auto', or udpin:127.0.0.1:14445 "
                         "to read through QGC's MAVLink forwarding")
    ap.add_argument("--baud", type=int, default=115200)
    args = ap.parse_args()

    master, _ = connect(args.device, args.baud)
    print(f"{OK} Connected (system {master.target_system})")

    audit_sensors(master)
    audit_compass(master)
    audit_gps(master)
    audit_flight_modes(master)
    audit_safety(master)
    audit_baseline(master)

    master.close()
    print(f"\n{INF} Audit complete — read-only, nothing was changed.")
    if FAILURES:
        print(f"\n{BAD} {len(FAILURES)} blocking problem(s):")
        for msg in FAILURES:
            print(f"       - {msg}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
