#!/usr/bin/env python3
"""
G.H.O.S.T. — apply params/ghost-f450-baseline.params to the board.

The baseline file exists to be loaded; this loads it without QGroundControl, so
it can be done from the same shell as everything else. It writes ONLY the
parameters named in that file -- a reviewed list with a written justification
per value in params/ghost-f450-baseline.md -- and never an arbitrary parameter.

    ./venv/bin/python tools/apply_baseline.py                        # show diff
    ./venv/bin/python tools/apply_baseline.py --apply                # write all
    ./venv/bin/python tools/apply_baseline.py --only COM_CPU_MAX --apply

Dry-run by default. Refuses an armed vehicle. Nothing here can spin a motor.
"""
import argparse
import os
import struct
import sys

from mavlink_common import (OK, BAD, INF, WRN, connect, read_param,
                            require_two_way)
from pymavlink import mavutil

BASELINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "params", "ghost-f450-baseline.params")

INT32 = mavutil.mavlink.MAV_PARAM_TYPE_INT32
REAL32 = mavutil.mavlink.MAV_PARAM_TYPE_REAL32


def load(path):
    """[(name, value, mavlink_type)] from a QGC .params file."""
    out = []
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 5:
                continue
            _sysid, _compid, name, value, ptype = parts[:5]
            ptype = int(ptype)
            out.append((name, int(float(value)) if ptype == INT32 else float(value),
                        ptype))
    return out


def write_param(master, name, value, ptype):
    """Set one parameter.

    PX4 carries INT32 parameters in the float field byte-for-byte rather than by
    numeric conversion; REAL32 goes across as an ordinary float. Using the wrong
    one writes a garbage value that reads back as nonsense.
    """
    if ptype == INT32:
        packed = struct.unpack("<f", struct.pack("<i", int(value)))[0]
    else:
        packed = float(value)
    master.mav.param_set_send(master.target_system, master.target_component,
                              name.encode(), packed, ptype)


def same(a, b):
    if a is None:
        return False
    return abs(float(a) - float(b)) < 1e-4


def main():
    ap = argparse.ArgumentParser(description="Apply the G.H.O.S.T. baseline parameters")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--apply", action="store_true", help="actually write")
    ap.add_argument("--only", action="append", metavar="PARAM",
                    help="restrict to this parameter (repeatable)")
    args = ap.parse_args()

    wanted = load(BASELINE)
    if args.only:
        keep = {n.upper() for n in args.only}
        unknown = keep - {n for n, _, _ in wanted}
        if unknown:
            print(f"{BAD} Not in the baseline file: {', '.join(sorted(unknown))}")
            sys.exit(1)
        wanted = [w for w in wanted if w[0] in keep]

    master, hb = connect(args.device, args.baud)
    if hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED:
        print(f"{BAD} Vehicle is ARMED. Refusing to change configuration.")
        sys.exit(1)
    print(f"{OK} Vehicle is disarmed.\n")
    require_two_way(master, args.device)

    changes = []
    for name, value, ptype in wanted:
        have = read_param(master, name)
        if same(have, value):
            print(f"  {OK} {name:16s} = {value}")
        else:
            print(f"  {WRN} {name:16s} = {have}  ->  {value}")
            changes.append((name, value, ptype))

    if not changes:
        print(f"\n{OK} Board already matches the baseline.")
        master.close()
        return

    if not args.apply:
        print(f"\n{WRN} Dry run — nothing written. {len(changes)} would change.")
        print(f"{WRN} Re-run with --apply.")
        master.close()
        return

    print(f"\n{INF} Writing {len(changes)} parameter(s) ...")
    failed = []
    for name, value, ptype in changes:
        write_param(master, name, value, ptype)
        readback = read_param(master, name)
        if same(readback, value):
            print(f"  {OK} {name} = {readback}")
        else:
            print(f"  {BAD} {name} readback = {readback}, expected {value}")
            failed.append(name)

    master.close()
    if failed:
        print(f"\n{BAD} did not take: {', '.join(failed)}")
        sys.exit(1)
    print(f"\n{OK} Done. Verify: ./venv/bin/python tools/preflight_audit.py")
    print(f"{INF} Some parameters only take effect after a reboot of the board.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
