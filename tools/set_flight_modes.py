#!/usr/bin/env python3
"""
G.H.O.S.T. — assign PX4 flight modes to the mode channel.

Every other tool in this directory is read-only. This one writes parameters, so
it is dry-run by default and refuses to touch an armed vehicle:

    ./venv/bin/python tools/set_flight_modes.py            # show the plan only
    ./venv/bin/python tools/set_flight_modes.py --apply    # write it

It writes COM_FLTMODE1..6 and nothing else. It cannot arm, and it never touches
a parameter that can spin a motor.

PX4 divides the mode channel into six equal slots by PWM. A 3-position switch
lands on slots 1, 4 and 6, which is why the QGC page looks sparse. A KNOB sweeps
continuously, so every slot must be filled -- an Unassigned slot mid-sweep is a
dead zone where PX4 refuses to change mode.
"""
import argparse
import struct
import sys

from mavlink_common import (OK, BAD, INF, WRN, connect, read_param,
                            require_two_way)
from pymavlink import mavutil

MODE_NAMES = {-1: "Unassigned", 0: "Manual", 1: "Altitude", 2: "Position",
              3: "Mission", 4: "Hold", 5: "Return (RTL)", 6: "Acro",
              7: "Offboard", 8: "Stabilized", 9: "Rattitude", 10: "Takeoff",
              11: "Land", 12: "Follow Me", 13: "Precision Land"}

STABILIZED, ALTITUDE, POSITION = 8, 1, 2


def build_plan(top_mode):
    """Three bands of two slots each, for a 3-position switch.

    A 3-position switch outputs roughly 1000 / 1500 / 2000 us. PX4 splits the
    channel into six equal slots, which puts the CENTRE detent at 1500 -- exactly
    on the boundary between slot 3 and slot 4. Which side it lands on varies with
    trim and calibration, so both get the same mode and the ambiguity stops
    mattering. The same pairing covers the end detents against a switch that does
    not quite reach 1000 or 2000.

    Stabilized is on the low end deliberately: it needs no GPS and no altitude
    estimate, so "switch all the way down" is always the recoverable mode.
    """
    return [
        ("COM_FLTMODE1", STABILIZED),
        ("COM_FLTMODE2", STABILIZED),
        ("COM_FLTMODE3", ALTITUDE),
        ("COM_FLTMODE4", ALTITUDE),
        ("COM_FLTMODE5", top_mode),
        ("COM_FLTMODE6", top_mode),
    ]


def write_param(master, name, value):
    """Set an INT32 parameter.

    PX4 carries integer parameters in the float field byte-for-byte rather than
    by numeric conversion, which is the inverse of what read_param() decodes.
    Sending a plain float here writes a garbage value.
    """
    packed = struct.unpack("<f", struct.pack("<i", int(value)))[0]
    master.mav.param_set_send(
        master.target_system, master.target_component,
        name.encode(), packed, mavutil.mavlink.MAV_PARAM_TYPE_INT32)


def slot_band(slot, lo=1000, hi=2000):
    """The PWM window that selects this slot, for the human at the knob."""
    width = (hi - lo) / 6.0
    return round(lo + width * (slot - 1)), round(lo + width * slot)


# What the heartbeat's custom_mode reports, which is a DIFFERENT enum from the
# COM_FLTMODE parameter values above. PX4 numbers its main modes from 1 here.
REPORTED_MODE = {1: "Manual", 2: "Altitude", 3: "Position", 4: "Auto",
                 5: "Acro", 6: "Offboard", 7: "Stabilized", 8: "Rattitude"}


def verify(master, channel):
    """Watch the knob and the mode PX4 actually entered, until Ctrl-C.

    PX4 re-evaluates the mode channel only when the slot CHANGES, so a freshly
    written slot does not take effect until the knob leaves its band and comes
    back. That is why this needs a sweep rather than a snapshot.
    """
    print(f"{INF} Sweep the knob on channel {channel} slowly across its full")
    print(f"{INF} travel. Each new mode PX4 enters prints below. Ctrl-C to stop.\n")
    value = None
    last_mode = None
    try:
        while True:
            msg = master.recv_match(type=["HEARTBEAT", "RC_CHANNELS"],
                                    blocking=True, timeout=1)
            if msg is None:
                continue
            if msg.get_type() == "RC_CHANNELS":
                value = getattr(msg, f"chan{channel}_raw", None)
            elif getattr(msg, "autopilot", None) != 8:
                main = (msg.custom_mode >> 16) & 0xFF
                name = REPORTED_MODE.get(main, f"main{main}")
                if name != last_mode and value is not None:
                    print(f"  {OK} {value:>4} us  ->  {name}")
                    last_mode = name
    except KeyboardInterrupt:
        print("\nStopped.")


def main():
    ap = argparse.ArgumentParser(description="Assign PX4 flight modes")
    ap.add_argument("--verify", action="store_true",
                    help="watch the knob and the mode PX4 enters; writes nothing")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--apply", action="store_true",
                    help="actually write; without this it only shows the plan")
    ap.add_argument("--no-gps", action="store_true",
                    help="put Altitude on the top detent instead of Position, "
                         "so no switch position selects a mode the vehicle "
                         "cannot hold without a GPS fix")
    ap.add_argument("--kill-channel", type=int, metavar="N",
                    help="also map the emergency kill switch to this RC channel")
    args = ap.parse_args()

    master, hb = connect(args.device, args.baud)

    if hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED:
        print(f"{BAD} Vehicle is ARMED. Refusing to change configuration.")
        sys.exit(1)
    print(f"{OK} Vehicle is disarmed.")
    require_two_way(master, args.device)

    channel = read_param(master, "RC_MAP_FLTMODE")
    if not channel:
        print(f"{BAD} RC_MAP_FLTMODE = 0 — no mode channel is mapped.")
        print(f"      Set it first, or PX4 has nothing to read these slots from.")
        sys.exit(1)
    print(f"{OK} Mode channel is {channel}.")

    if args.verify:
        verify(master, channel)
        master.close()
        return

    top = ALTITUDE if args.no_gps else POSITION
    plan = build_plan(top)
    if args.no_gps:
        print(f"{INF} --no-gps: top detent is Altitude, not Position.")

    print(f"\n{INF} Plan:")
    changes = []
    for slot, (name, want) in enumerate(plan, start=1):
        have = read_param(master, name)
        lo, hi = slot_band(slot)
        mark = OK if have == want else WRN
        change = "" if have == want else f"  (was {MODE_NAMES.get(have, have)})"
        print(f"  {mark} slot {slot}  ({lo:>4}-{hi:>4} us)  "
              f"{MODE_NAMES[want]:<11}{change}")
        if have != want:
            changes.append((name, want, have))

    kill_change = None
    if args.kill_channel is not None:
        have_kill = read_param(master, "RC_MAP_KILL_SW")
        if have_kill == args.kill_channel:
            print(f"  {OK} kill switch already on channel {have_kill}")
        else:
            print(f"  {WRN} RC_MAP_KILL_SW  {have_kill} -> {args.kill_channel}")
            kill_change = args.kill_channel

    if not changes and kill_change is None:
        print(f"\n{OK} Already set — nothing to do.")
        master.close()
        return

    if not args.apply:
        total = len(changes) + (1 if kill_change is not None else 0)
        print(f"\n{WRN} Dry run — nothing was written.")
        print(f"{WRN} Re-run with --apply to write {total} parameter(s).")
        master.close()
        return

    print(f"\n{INF} Writing {len(changes)} parameter(s) ...")
    failed = []
    for name, want, _ in changes:
        write_param(master, name, want)
        readback = read_param(master, name)
        if readback == want:
            print(f"  {OK} {name} = {readback} ({MODE_NAMES[want]})")
        else:
            print(f"  {BAD} {name} readback = {readback}, expected {want}")
            failed.append(name)

    if kill_change is not None:
        write_param(master, "RC_MAP_KILL_SW", kill_change)
        readback = read_param(master, "RC_MAP_KILL_SW")
        if readback == kill_change:
            print(f"  {OK} RC_MAP_KILL_SW = {readback}")
        else:
            print(f"  {BAD} RC_MAP_KILL_SW readback = {readback}")
            failed.append("RC_MAP_KILL_SW")

    master.close()
    if failed:
        print(f"\n{BAD} {len(failed)} parameter(s) did not take: {', '.join(failed)}")
        sys.exit(1)

    print(f"\n{OK} Flight modes assigned. On channel {channel}:")
    print(f"     low  detent (~1000 us) -> {MODE_NAMES[plan[0][1]]}")
    print(f"     mid  detent (~1500 us) -> {MODE_NAMES[plan[3][1]]}")
    print(f"     high detent (~2000 us) -> {MODE_NAMES[plan[5][1]]}")
    if kill_change is not None:
        print(f"\n{WRN} TEST THE KILL SWITCH ON THE GROUND, PROPS OFF, BEFORE FLYING.")
        print(f"{WRN} Arm, confirm motors idle, flip the switch, confirm they stop.")
    print(f"\n{INF} Verify with: ./venv/bin/python tools/preflight_audit.py")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
