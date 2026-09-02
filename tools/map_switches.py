#!/usr/bin/env python3
"""
G.H.O.S.T. — FS-i6X switch mapper.

Answers the question QGroundControl's radio page does not: *which channel does
each switch actually drive, and how many positions does PX4 see?* One switch at
a time, so the answer is unambiguous.

    ./venv/bin/python tools/map_switches.py
    ./venv/bin/python tools/map_switches.py --seconds 10   # slower, more relaxed

Read-only: samples RC_CHANNELS, sends no command, never arms.
Close QGroundControl first — only one program can own the serial port.
"""
import argparse
import collections
import sys
import time

from mavlink_common import OK, BAD, INF, WRN, connect, read_param
from pymavlink import mavutil

# The stock FS-i6X switch complement. Position counts are what the radio ships
# with; the tool reports what PX4 actually sees, which is the number that
# matters if the transmitter has been reconfigured.
# expected_positions of 0 means a continuous control (a knob), which has no
# detents to count — it is here because the stock FS-i6X ships with Ch5 = VrA
# and Ch6 = VrB, so a "switch does nothing" report is usually really "the
# channel is still bound to the knob".
SWITCHES = [
    ("SwA", 2),
    ("SwB", 3),
    ("SwC", 3),
    ("SwD", 2),
    ("VrA knob (turn it fully)", 0),
    ("VrB knob (turn it fully)", 0),
]

# Two readings of the same switch position wander by a few microseconds. Values
# closer together than this are the same detent, not two of them.
DETENT_TOLERANCE = 60


def drain(master):
    """Discard buffered messages, so a window only sees what happened in it."""
    while master.recv_match(blocking=False) is not None:
        pass


def sample(master, seconds):
    """Collect every valid value each channel took during the window."""
    seen = collections.defaultdict(list)
    end = time.time() + seconds
    while time.time() < end:
        msg = master.recv_match(type="RC_CHANNELS", blocking=True, timeout=0.5)
        if msg is None:
            continue
        for i in range(1, 9):
            value = getattr(msg, f"chan{i}_raw", 0)
            if 500 <= value <= 2500:      # 0 and 65535 mean "no such channel"
                seen[i].append(value)
    return seen


def detents(values):
    """Collapse a channel's readings into the distinct positions it rested at."""
    groups = []
    for value in sorted(values):
        if not groups or value - groups[-1][-1] > DETENT_TOLERANCE:
            groups.append([value])
        else:
            groups[-1].append(value)
    return [round(sum(g) / len(g)) for g in groups]


def classify(values):
    """Tell a switch from a knob.

    A switch jumps between two or three discrete values and is never caught in
    between. A knob sweeps, so it leaves a trail of intermediate readings. The
    count of distinct detents separates them: three or fewer means a switch.
    """
    positions = detents(values)
    if len(positions) >= 4:
        return "knob", positions
    return "switch", positions


def moved_channels(seen):
    """{channel: [detent, ...]} for channels that actually changed."""
    out = {}
    for channel, values in seen.items():
        if max(values) - min(values) > 100:
            out[channel] = detents(values)
    return out


def watch(master):
    """Print every channel change as it happens, until Ctrl-C.

    The windowed walkthrough can miss a control that was moved early, late, or
    returned to where it started. This mode cannot: it reports the transition
    itself, the moment it occurs, at whatever pace you work.
    """
    print(f"{INF} Live. Move ONE control at a time and watch for a line to appear.")
    print(f"{INF} Sticks first, to prove the display works, then every switch")
    print(f"{INF} and both knobs. Ctrl-C when you are done.\n")
    print(f"  {'time':>7}  channel   change")

    last = {}
    history = collections.defaultdict(set)
    start = time.time()
    try:
        while True:
            msg = master.recv_match(type="RC_CHANNELS", blocking=True, timeout=1)
            if msg is None:
                continue
            for i in range(1, 9):
                value = getattr(msg, f"chan{i}_raw", 0)
                if not (500 <= value <= 2500):
                    continue
                history[i].add(value)
                previous = last.get(i)
                if previous is None:
                    last[i] = value
                elif abs(value - previous) > 40:
                    tag = "  <-- STICK" if i <= 4 else ""
                    print(f"  {time.time() - start:6.1f}s  ch{i}       "
                          f"{previous} -> {value}{tag}")
                    last[i] = value
    except KeyboardInterrupt:
        pass

    print(f"\n=== Everything that moved ===")
    quiet = []
    for i in range(1, 9):
        values = history.get(i)
        if not values:
            continue
        positions = detents(list(values))
        if max(values) - min(values) > 100:
            kind, positions = classify(list(values))
            if kind == "knob":
                print(f"  {WRN} ch{i}: KNOB (swept through "
                      f"{len(positions)} values) — not a switch.")
                print(f"       Reassign it to SwC or SwD in Functions -> Aux. channels.")
            else:
                print(f"  {OK} ch{i}: SWITCH, {len(positions)} position(s) — "
                      f"{', '.join(str(p) for p in positions)}")
        else:
            quiet.append(f"ch{i} ({sorted(values)[-1]})")
    if quiet:
        print(f"  {WRN} never moved: {', '.join(quiet)}")


def main():
    ap = argparse.ArgumentParser(description="Map FS-i6X switches to channels")
    ap.add_argument("--watch", action="store_true",
                    help="continuous mode: report every change as it happens")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seconds", type=int, default=7,
                    help="sampling window per switch (default: 7)")
    args = ap.parse_args()

    master, _ = connect(args.device, args.baud)
    print(f"{OK} Connected (system {master.target_system})\n")

    first = master.recv_match(type="RC_CHANNELS", blocking=True, timeout=5)
    if first is None:
        print(f"{BAD} No RC_CHANNELS. Transmitter off, receiver unbound, or PPM")
        print(f"      output never enabled. See docs/03-RADIO-FS-I6X.md §3.1 and §3.3")
        sys.exit(1)
    print(f"{INF} Receiver is sending {first.chancount} channels.")
    print(f"{INF} Channels 1-4 are the sticks; everything else is spare.\n")

    if args.watch:
        watch(master)
        master.close()
        return

    print("For each switch: flip it slowly through ALL of its positions, then")
    print("leave it wherever you like. Press Enter to begin each one.\n")

    found = {}
    for name, expected_positions in SWITCHES:
        input(f"  ==> Ready to test {name}?  Press Enter, then flip it. ")
        drain(master)
        print(f"      sampling {args.seconds}s — flip {name} now ...")
        seen = sample(master, args.seconds)
        moved = moved_channels(seen)

        if not moved:
            print(f"  {WRN} {name}: nothing moved — not assigned to any channel.\n")
            continue
        for channel, positions in sorted(moved.items()):
            marker = OK if len(positions) >= 2 else WRN
            print(f"  {marker} {name} -> channel {channel}   "
                  f"{len(positions)} position(s): "
                  f"{', '.join(str(p) for p in positions)}")
            if expected_positions and len(positions) < expected_positions:
                print(f"       (a stock {name} has {expected_positions} positions — "
                      f"move it through all of them if you did not)")
            if expected_positions == 0:
                print(f"       ^ this channel is bound to the KNOB, not a switch.")
                print(f"         Reassign it in Functions -> Aux. channels.")
            found[name] = (channel, positions)
        print()

    # --- what PX4 currently does with those channels ---
    print("=== How PX4 is currently wired to those channels ===")
    fltmode = read_param(master, "RC_MAP_FLTMODE")
    kill = read_param(master, "RC_MAP_KILL_SW")
    print(f"  {INF} RC_MAP_FLTMODE  = {fltmode}  (mode switch reads this channel)")
    mark = OK if kill else BAD
    print(f"  {mark} RC_MAP_KILL_SW  = {kill}"
          f"{'  — NO KILL SWITCH' if not kill else ''}")

    print("\n=== Suggested assignment ===")
    switches = {n: v for n, v in found.items() if n.startswith("Sw")}
    three = [n for n, (_, p) in switches.items() if len(p) >= 3]
    two = [n for n, (_, p) in switches.items() if len(p) == 2]
    if three:
        name = three[0]
        channel = switches[name][0]
        print(f"  Flight mode -> {name} (channel {channel}), a 3-position switch:")
        print(f"     slot 1 = Stabilized, slot 4 = Altitude, slot 6 = Position")
        print(f"     set RC_MAP_FLTMODE = {channel}")
    else:
        print(f"  {WRN} No 3-position switch found. Flight modes need one for three")
        print(f"       modes on one switch. Assign SwB or SwC in Aux. channels.")
    if two:
        name = two[-1]
        channel = switches[name][0]
        print(f"  Kill switch -> {name} (channel {channel}), a 2-position switch:")
        print(f"     set RC_MAP_KILL_SW = {channel}")
    else:
        print(f"  {WRN} No 2-position switch found for the kill switch.")

    print(f"\n{INF} Nothing was changed. Set these in QGroundControl:")
    print(f"{INF}   Vehicle Setup -> Flight Modes")

    master.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
