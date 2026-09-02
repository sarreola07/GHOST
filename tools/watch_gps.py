#!/usr/bin/env python3
"""
G.H.O.S.T. — live GPS watcher.

Two jobs: proving the receiver is wired correctly on the bench, and watching
satellites climb while you wait for a fix in the field.

    ./venv/bin/python tools/watch_gps.py
    ./venv/bin/python tools/watch_gps.py --device udpin:127.0.0.1:14445

GPS_RAW_INT is a STREAMED message, so unlike the parameter tools this one works
over QGC's one-way MAVLink forwarding -- you can leave QGroundControl connected.

Read-only. Never arms.

PX4's fix_type is NOT MAVLink's. In PX4, 0 means "no position fix", NOT "no
receiver" -- which is exactly what a perfectly healthy module reports indoors.
You cannot tell a dead cable from a missing sky view by watching fix_type, so
this tool asks the driver directly instead (--driver, on by default over serial):

    rate reading > 0 B/s   receiver is wired and talking. fix_type 0 is SKY.
    rate reading = 0 B/s   nothing arriving. THEN it is wiring.
"""
import argparse
import sys
import time

from mavlink_common import OK, BAD, INF, WRN, connect
from pymavlink import mavutil

FIX = {0: "no fix yet", 1: "no fix (dead reckoning)", 2: "2D fix", 3: "3D fix",
       4: "DGPS", 5: "RTK float", 6: "RTK fixed"}

SHELL_DEV = 10  # SERIAL_CONTROL_DEV_SHELL

# PX4 will not hold position on a marginal fix. Six satellites is the usual
# floor for Position mode; below ten it wanders.
SATS_USABLE = 6
SATS_GOOD = 10


def driver_byte_rate(master):
    """Bytes/sec the GPS driver is actually receiving, via PX4's MAVLink shell.

    This is the only signal that separates "no sky" from "no cable": GPS_RAW_INT
    reports fix_type 0 for both. Returns None if the shell is unavailable.
    """
    flags = (mavutil.mavlink.SERIAL_CONTROL_FLAG_EXCLUSIVE
             | mavutil.mavlink.SERIAL_CONTROL_FLAG_RESPOND
             | mavutil.mavlink.SERIAL_CONTROL_FLAG_MULTI)

    def send(text):
        raw = text.encode()
        master.mav.serial_control_send(SHELL_DEV, flags, 0, 0, len(raw),
                                       list(raw) + [0] * (70 - len(raw)))

    send("\n")
    time.sleep(1.0)
    while master.recv_match(type="SERIAL_CONTROL", blocking=False):
        pass
    send("gps status\n")

    chunks = []
    deadline = time.time() + 6
    while time.time() < deadline:
        msg = master.recv_match(type="SERIAL_CONTROL", blocking=True, timeout=0.5)
        if msg and msg.count:
            chunks.append(bytes(msg.data[:msg.count]).decode("utf-8", "replace"))
    text = "".join(chunks)
    for line in text.splitlines():
        if "rate reading" in line:
            digits = "".join(c for c in line if c.isdigit() or c == ".")
            try:
                return float(digits)
            except ValueError:
                return None
    return None


def main():
    ap = argparse.ArgumentParser(description="Watch the GPS come alive")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seconds", type=int, default=0,
                    help="stop after N seconds (default: run until Ctrl-C)")
    ap.add_argument("--no-driver", action="store_true",
                    help="skip the driver byte-rate probe (needs a two-way link)")
    args = ap.parse_args()

    master, _ = connect(args.device, args.baud)

    rate = None
    if not args.no_driver and not str(args.device).startswith(("udp", "tcp")):
        print(f"{INF} Asking the GPS driver what it is receiving ...")
        rate = driver_byte_rate(master)
        if rate is None:
            print(f"  {WRN} driver status unavailable — falling back to fix_type only")
        elif rate > 0:
            print(f"  {OK} receiver is sending {rate:.0f} B/s — WIRING IS FINE.")
            print(f"       Any lack of fix from here is sky, not cable.")
        else:
            print(f"  {BAD} 0 B/s — nothing arriving. This one really is wiring.")

    print(f"\n{INF} Watching GPS. Ctrl-C to stop.\n")
    print(f"  {'time':>6}  {'fix':<22} {'sats':>5}  {'eph':>6}")

    best = 0
    ever_had_data = False
    start = time.time()
    deadline = start + args.seconds if args.seconds else None
    last_line = None

    try:
        while deadline is None or time.time() < deadline:
            msg = master.recv_match(type="GPS_RAW_INT", blocking=True, timeout=2)
            if msg is None:
                continue
            eph = "-" if msg.eph in (0, 65535, 9999) else f"{msg.eph / 100.0:.2f}"
            line = (msg.fix_type, msg.satellites_visible)
            if msg.fix_type > 0 or msg.satellites_visible > 0:
                ever_had_data = True
            best = max(best, msg.fix_type)
            if line != last_line:
                mark = OK if msg.fix_type >= 3 else (WRN if msg.fix_type > 0 else BAD)
                print(f"  {time.time() - start:5.0f}s  {mark} "
                      f"{FIX.get(msg.fix_type, msg.fix_type):<22} "
                      f"{msg.satellites_visible:>3}  {eph:>6}")
                last_line = line
    except KeyboardInterrupt:
        pass

    print(f"\n=== Verdict ===")
    if best == 0 and rate is not None and rate > 0:
        print(f"  {WRN} No fix, but the receiver is healthy ({rate:.0f} B/s).")
        print(f"      This is a SKY problem. Get clear of buildings and roofs and")
        print(f"      give it 1-5 minutes on a cold start. Indoors it will never fix.")
    elif best == 0 and rate == 0:
        print(f"  {BAD} No fix AND no bytes arriving — check the 6-pin GPS cable,")
        print(f"      that it is in the GPS port and not TELEM, and both ends seated.")
    elif best == 0:
        print(f"  {WRN} No fix. fix_type 0 usually just means no sky view —")
        print(f"      run again outdoors before suspecting hardware.")
    elif best < 3:
        print(f"  {WRN} The receiver is talking, but never reached a 3D fix.")
        print(f"      That IS a sky problem now — get clear of buildings and")
        print(f"      give it 1-5 minutes on a cold start.")
    else:
        print(f"  {OK} 3D fix reached. Position mode is available.")
        print(f"      Wait for {SATS_GOOD}+ satellites before trusting it to hold.")
    master.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
