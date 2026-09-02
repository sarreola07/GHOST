#!/usr/bin/env python3
"""
G.H.O.S.T. — safety switch monitor.

Answers whether the physical safety switch is registering your presses, which
is the difference between "press it differently" and "the switch is faulty".

    ./venv/bin/python tools/watch_safety.py

Press and HOLD the switch for about a second. Every state change prints.

What the LED means, which is the same fact from the other side:

    fast blink   system not ready to arm, or safety still engaged
    solid        safety DISENGAGED -- the state you need to arm

PX4 reports the same thing as safety_off: True. If presses register here but
the LED never goes solid, the LED is the broken part; if nothing registers,
it is the switch or its cable.

Read-only. Never arms.
"""
import argparse
import sys
import time

from mavlink_common import OK, BAD, INF, WRN, connect
from pymavlink import mavutil

SHELL = 10
FLAGS = (mavutil.mavlink.SERIAL_CONTROL_FLAG_EXCLUSIVE
         | mavutil.mavlink.SERIAL_CONTROL_FLAG_RESPOND
         | mavutil.mavlink.SERIAL_CONTROL_FLAG_MULTI)


def shell(master, cmd, seconds=3.0):
    raw = cmd.encode()
    master.mav.serial_control_send(SHELL, FLAGS, 0, 0, len(raw),
                                   list(raw) + [0] * (70 - len(raw)))
    chunks = []
    deadline = time.time() + seconds
    while time.time() < deadline:
        msg = master.recv_match(type="SERIAL_CONTROL", blocking=True, timeout=0.5)
        if msg and msg.count:
            chunks.append(bytes(msg.data[:msg.count]).decode("utf-8", "replace"))
    return "".join(chunks)


def read_safety(master):
    """(available, safety_off) from PX4's safety topic, or (None, None)."""
    text = shell(master, "listener safety\n", 3.0)
    available = off = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("safety_switch_available:"):
            available = s.endswith("True")
        elif s.startswith("safety_off:"):
            off = s.endswith("True")
    return available, off


def main():
    ap = argparse.ArgumentParser(description="Watch the safety switch")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seconds", type=int, default=45)
    args = ap.parse_args()

    master, _ = connect(args.device, args.baud)
    shell(master, "\n", 1.0)

    available, off = read_safety(master)
    if available is None:
        print(f"{BAD} Could not read the safety topic.")
        sys.exit(1)
    print(f"\n  {OK if available else BAD} switch detected by PX4: {available}")
    print(f"  {'SAFETY OFF — ready to arm' if off else 'SAFETY ON — will refuse to arm'}"
          f"   (LED should be {'SOLID' if off else 'BLINKING'})")

    print(f"\n{INF} Press and HOLD the switch for ~1 second. Do it a few times.")
    print(f"{INF} Watching {args.seconds}s. Every registered change prints.\n")

    changes = 0
    last = off
    end = time.time() + args.seconds
    while time.time() < end:
        _, now = read_safety(master)
        if now is not None and now != last:
            changes += 1
            print(f"  {OK} {time.time() - (end - args.seconds):5.1f}s  "
                  f"safety_off: {last} -> {now}   "
                  f"(LED {'SOLID' if now else 'BLINKING'})")
            last = now

    print(f"\n=== Verdict ===")
    if changes == 0:
        print(f"  {BAD} No presses registered in {args.seconds}s.")
        print(f"      PX4 never saw the switch change state. That is the switch")
        print(f"      itself or its cable, not your technique. Check the connector")
        print(f"      at the Pixhawk's SWITCH port, and try a known-good switch.")
    else:
        print(f"  {OK} {changes} state change(s) registered — the switch WORKS.")
        print(f"      If arming still fails, you are releasing it too early or")
        print(f"      arming before it latches. Hold until the LED is solid, then arm.")
    print(f"  {INF} final state: safety_off={last} "
          f"({'READY TO ARM' if last else 'WILL REFUSE TO ARM'})")
    master.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
