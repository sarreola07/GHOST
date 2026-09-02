#!/usr/bin/env python3
"""
G.H.O.S.T. — power module calibration.

Gets PX4 reading the battery, then makes that reading true against a multimeter.

    ./venv/bin/python tools/calibrate_power.py                  # report only
    ./venv/bin/python tools/calibrate_power.py --seed           # get A reading
    ./venv/bin/python tools/calibrate_power.py --measured 11.84 # make it TRUE

Why two steps: BAT1_V_DIV of -1 means "unset". PX4 then cannot scale the ADC and
reports voltage as UINT16_MAX -- 65.53 V, its sentinel for "no reading" -- which
also fails the battery preflight check and blocks arming. Seeding the board
default produces a plausible reading; the multimeter step makes it accurate.

Guessing the divider means the low-battery failsafe fires at the wrong voltage
in one direction or the other. Measure it.

Writes only BAT1_V_DIV and BAT1_A_PER_V. Never arms.
"""
import argparse
import struct
import sys

from mavlink_common import (OK, BAD, INF, WRN, connect, read_param,
                            require_two_way)
from pymavlink import mavutil

# The FMUv2 / Pixhawk 2.4.8 board default, and the value this airframe carried
# before the 6001 -> 4001 airframe change wiped it. A starting point, not an
# answer: the real divider depends on the individual power module.
FMUV2_DEFAULT_V_DIV = 10.177939
FMUV2_DEFAULT_A_PER_V = 15.391030

NO_READING = 65.535  # UINT16_MAX millivolts, PX4's "I have no value" sentinel


def write_param(master, name, value):
    """BAT1_* are REAL32, so the float crosses the wire as an ordinary float."""
    master.mav.param_set_send(master.target_system, master.target_component,
                              name.encode(), float(value),
                              mavutil.mavlink.MAV_PARAM_TYPE_REAL32)


def reported_voltage(master, samples=6):
    """Median-ish battery voltage PX4 currently believes, or None."""
    values = []
    for _ in range(samples):
        msg = master.recv_match(type="SYS_STATUS", blocking=True, timeout=3)
        if msg:
            values.append(msg.voltage_battery / 1000.0)
    if not values:
        return None
    values.sort()
    return values[len(values) // 2]


def main():
    ap = argparse.ArgumentParser(description="Calibrate the power module")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seed", action="store_true",
                    help="write the FMUv2 default divider, to get a reading at all")
    ap.add_argument("--measured", type=float, metavar="VOLTS",
                    help="pack voltage from a multimeter; computes the true divider")
    ap.add_argument("--amps-per-volt", type=float, metavar="A_PER_V",
                    help="set BAT1_A_PER_V explicitly (needs a clamp meter)")
    ap.add_argument("--capacity", type=float, metavar="MAH",
                    help="pack capacity in mAh, from the label")
    args = ap.parse_args()

    master, hb = connect(args.device, args.baud)
    require_two_way(master, args.device)
    if hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED:
        print(f"{BAD} Vehicle is ARMED. Refusing to change configuration.")
        sys.exit(1)

    cells = read_param(master, "BAT1_N_CELLS")
    div = read_param(master, "BAT1_V_DIV")
    apv = read_param(master, "BAT1_A_PER_V")
    volts = reported_voltage(master)

    print(f"\n=== Power module ===")
    print(f"  {INF} cells        = {cells}S")
    print(f"  {INF} BAT1_V_DIV   = {div}")
    print(f"  {INF} BAT1_A_PER_V = {apv}")
    if volts is None:
        print(f"  {BAD} no SYS_STATUS — cannot read voltage")
        sys.exit(1)
    if abs(volts - NO_READING) < 0.05:
        print(f"  {BAD} voltage      = {volts:.2f} V  <- PX4's 'NO READING' sentinel")
    else:
        print(f"  {OK} voltage      = {volts:.2f} V   "
              f"({volts / cells:.2f} V/cell)" if cells else "")

    if args.seed:
        print(f"\n{INF} Seeding the FMUv2 defaults so PX4 produces a reading ...")
        write_param(master, "BAT1_V_DIV", FMUV2_DEFAULT_V_DIV)
        write_param(master, "BAT1_A_PER_V", FMUV2_DEFAULT_A_PER_V)
        print(f"  {OK} BAT1_V_DIV   = {read_param(master, 'BAT1_V_DIV')}")
        print(f"  {OK} BAT1_A_PER_V = {read_param(master, 'BAT1_A_PER_V')}")
        again = reported_voltage(master)
        if again is not None and abs(again - NO_READING) > 0.05:
            print(f"  {OK} voltage now  = {again:.2f} V")
            print(f"\n{INF} Now measure the pack and run:")
            print(f"{INF}   ./venv/bin/python tools/calibrate_power.py --measured <volts>")
        else:
            print(f"  {BAD} still no reading ({again}).")
            print(f"      The divider is not the problem. Check that the power module's")
            print(f"      6-pin cable is seated in the Pixhawk's POWER port, and that")
            print(f"      the module itself is passing the pack through.")
        master.close()
        return

    if args.capacity is not None:
        write_param(master, "BAT1_CAPACITY", args.capacity)
        print(f"\n  {OK} BAT1_CAPACITY = {read_param(master, 'BAT1_CAPACITY')} mAh")

    if args.amps_per_volt is not None:
        write_param(master, "BAT1_A_PER_V", args.amps_per_volt)
        print(f"\n  {OK} BAT1_A_PER_V = {read_param(master, 'BAT1_A_PER_V')}")

    if args.measured is not None:
        if div is None or div <= 0:
            print(f"\n{BAD} BAT1_V_DIV is {div} — cannot scale from an unset divider.")
            print(f"      Run --seed first, then measure and re-run.")
            sys.exit(1)
        if abs(volts - NO_READING) < 0.05 or volts <= 0:
            print(f"\n{BAD} PX4 has no valid voltage to scale from.")
            print(f"      Run --seed first.")
            sys.exit(1)

        new_div = div * (args.measured / volts)
        print(f"\n{INF} measured {args.measured:.2f} V, PX4 reads {volts:.2f} V")
        print(f"{INF} new divider = {div:.4f} x ({args.measured:.2f} / {volts:.2f})"
              f" = {new_div:.4f}")
        if not 1.0 < new_div < 100.0:
            print(f"{BAD} {new_div:.4f} is not a plausible divider. Check the")
            print(f"      multimeter reading and the pack connection before writing.")
            sys.exit(1)

        write_param(master, "BAT1_V_DIV", new_div)
        readback = read_param(master, "BAT1_V_DIV")
        final = reported_voltage(master)
        print(f"  {OK} BAT1_V_DIV = {readback}")
        if final is not None:
            error = abs(final - args.measured)
            mark = OK if error < 0.15 else WRN
            print(f"  {mark} PX4 now reads {final:.2f} V "
                  f"(measured {args.measured:.2f}, error {error:.2f} V)")
        print(f"\n{INF} Low battery fires at {read_param(master, 'BAT_LOW_THR')} "
              f"remaining, critical at {read_param(master, 'BAT_CRIT_THR')}.")

    if (not args.seed and args.measured is None
            and args.amps_per_volt is None and args.capacity is None):
        print(f"\n{INF} Nothing written. Use --seed, then --measured <volts>.")
    master.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
