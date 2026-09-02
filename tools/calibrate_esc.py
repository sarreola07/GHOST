#!/usr/bin/env python3
"""
G.H.O.S.T. — ESC calibration.

Teaches all four ESCs the same idle and full-throttle pulse widths. Mismatched
ESCs are a classic cause of an uneven, wobbling hover: each motor interprets the
same command slightly differently, and the controller spends its authority
fighting the difference instead of flying.

    ./venv/bin/python tools/calibrate_esc.py --props-off

THIS IS THE ONLY TOOL HERE THAT COMMANDS MOTORS. It drives them to FULL THROTTLE.
The --props-off flag is mandatory and is your assertion that the propellers are
physically off the aircraft -- not loose, not "probably", off.

PX4 will not start with the battery connected: the ESCs latch into programming
mode only by hearing maximum throttle at the instant they power up. So the
sequence is unavoidably physical --

    1. battery DISCONNECTED, USB connected   (this tool verifies it)
    2. calibration starts, PX4 commands max throttle
    3. YOU plug the battery in
    4. ESCs beep to acknowledge, PX4 drops to minimum
    5. ESCs beep again to confirm, and the range is stored

Nothing here arms the vehicle.
"""
import argparse
import sys
import time

from mavlink_common import (OK, BAD, INF, WRN, connect, read_param,
                            require_two_way)
from pymavlink import mavutil

NO_READING = 65.535  # PX4's "no battery sensed" sentinel, in volts


def battery_volts(master, timeout=5):
    msg = master.recv_match(type="SYS_STATUS", blocking=True, timeout=timeout)
    if msg is None:
        return None
    return msg.voltage_battery / 1000.0


def stream_status(master, seconds, label):
    """Relay PX4's own STATUSTEXT, which is where the prompts and beeps land."""
    print(f"\n{INF} {label}")
    seen = set()
    end = time.time() + seconds
    while time.time() < end:
        msg = master.recv_match(type="STATUSTEXT", blocking=True, timeout=1)
        if not msg:
            continue
        text = msg.text.strip()
        if text and text not in seen:
            seen.add(text)
            mark = BAD if msg.severity <= 3 else (WRN if msg.severity == 4 else INF)
            print(f"  {mark} {text}")
    return seen


def main():
    ap = argparse.ArgumentParser(description="Calibrate the ESCs")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--props-off", action="store_true",
                    help="REQUIRED. Asserts the propellers are physically removed.")
    args = ap.parse_args()

    if not args.props_off:
        print(f"{BAD} Refusing to run without --props-off.")
        print("      This spins every motor to FULL THROTTLE. Take the props off")
        print("      the aircraft, then re-run with --props-off.")
        sys.exit(1)

    master, hb = connect(args.device, args.baud)
    require_two_way(master, args.device)

    if hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED:
        print(f"{BAD} Vehicle is ARMED. Disarm before calibrating.")
        sys.exit(1)
    print(f"{OK} Vehicle is disarmed.")

    print(f"{INF} PWM range PX4 will teach the ESCs: "
          f"{read_param(master, 'PWM_MAIN_MIN')} - {read_param(master, 'PWM_MAIN_MAX')} us")

    volts = battery_volts(master)
    if volts is None:
        print(f"{BAD} No SYS_STATUS — cannot tell whether the battery is connected.")
        sys.exit(1)
    if volts < NO_READING - 0.05 and volts > 1.0:
        print(f"\n{BAD} Battery appears CONNECTED ({volts:.2f} V).")
        print("      Unplug the flight battery, leave USB connected, and re-run.")
        print("      The ESCs only enter programming mode by hearing full throttle")
        print("      at power-up, so they must be unpowered when this starts.")
        sys.exit(1)
    print(f"{OK} Battery is disconnected (reads {volts:.2f} V = no sensor).")

    print(f"\n{WRN} ==================================================")
    print(f"{WRN}  MOTORS WILL RUN AT FULL THROTTLE. PROPS OFF.")
    print(f"{WRN}  Stand clear of the motor arms.")
    print(f"{WRN} ==================================================")

    print(f"\n{INF} Starting ESC calibration ...")
    master.mav.command_long_send(
        master.target_system, master.target_component,
        mavutil.mavlink.MAV_CMD_PREFLIGHT_CALIBRATION, 0,
        0, 0, 0, 0, 0, 0, 1)      # param7 = 1 -> ESC calibration

    stream_status(master, 6, "PX4 says:")

    print(f"\n{WRN} >>> PLUG THE FLIGHT BATTERY IN NOW <<<")
    print(f"{INF} Listen for the ESCs' rising tones, then a confirming beep.")

    # Generous window: the operator is plugging a battery in with their hands,
    # and this tool's output does not reach them until it exits.
    seen = set()
    battery_seen = False
    end = time.time() + 60
    print(f"{INF} Waiting up to 60s for the battery and the ESC tones ...")
    while time.time() < end:
        msg = master.recv_match(type=["STATUSTEXT", "SYS_STATUS"],
                                blocking=True, timeout=1)
        if not msg:
            continue
        if msg.get_type() == "SYS_STATUS":
            volts = msg.voltage_battery / 1000.0
            if not battery_seen and 1.0 < volts < NO_READING - 0.05:
                battery_seen = True
                print(f"  {OK} Battery detected at {volts:.2f} V "
                      f"({time.time() - (end - 60):.0f}s in)")
            continue
        text = msg.text.strip()
        if text and text not in seen:
            seen.add(text)
            mark = BAD if msg.severity <= 3 else (WRN if msg.severity == 4 else INF)
            print(f"  {mark} {text}")
    if not battery_seen:
        print(f"  {WRN} Never saw the battery come up.")
    blob = " ".join(seen).lower()

    print(f"\n=== Result ===")
    if any(k in blob for k in ("esc calibration successful", "calibration done", "successful")):
        print(f"  {OK} ESC calibration completed.")
    elif any(k in blob for k in ("failed", "denied", "timeout")):
        print(f"  {BAD} PX4 reported a failure — see the messages above.")
    else:
        print(f"  {WRN} No explicit confirmation seen.")
        print(f"      That is common: some ESCs confirm only with tones. Verify by")
        print(f"      running the motor test in QGroundControl and checking that all")
        print(f"      four spin up together and at the same speed.")
    print(f"\n{INF} Disconnect the battery before doing anything else.")
    master.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Disconnect the battery.")
        sys.exit(1)
