# Step 0 — Verify the environment

One command. Run it before you touch anything, and again whenever something
that used to work stops working.

```bash
python3 tools/doctor.py
```

It is safe to run at any time: it is **read-only**, sends no command that can
move a motor, and never arms.

---

## What it checks

| Section | Answers |
|---|---|
| **Host** | Is the OS and Python version usable? |
| **Python environment** | Does `./venv` exist, with `pymavlink` and `pyserial` in it? |
| **Ground station** | Is QGroundControl installed, what version, is it running? |
| **Serial link** | Is a flight controller on a port, and **who owns that port**? |
| **Flight controller** | Heartbeat, firmware version, airframe, sensors — by running `check_pixhawk.py` |

`doctor.py` deliberately runs under the **system** `python3` with no
dependencies. It is the tool you run on a fresh machine to be told that the
venv does not exist yet — so it cannot itself depend on the venv. Everything
that needs `pymavlink` is delegated to the other tools in `tools/`, which run
under `./venv`.

Exit code is `0` when nothing failed, `1` otherwise, so it can gate a script.

---

## The serial port is the usual problem

Only one program can own the serial port. QGroundControl takes it the moment it
connects, and anything else then sees **silence rather than an error** — which
looks exactly like a dead board.

`doctor.py` names the offender:

```
=== Serial link ===
  [ OK ] flight controller at /dev/cu.usbmodem01
  [WARN] port is held by QGroundControl (pid 49031)
```

Two ways out:

**Quit QGroundControl**, then re-run. Simplest, and gives the cleanest read.

**Or leave QGC running and use its MAVLink forwarding — with one big caveat.**
In QGC: Application Settings → **Telemetry** → *MAVLink Forwarding* → **Enable**
(QGC 5.x defaults the host box to `localhost:14445`). Then:

```bash
python3 tools/doctor.py --udp
```

> **QGC's forwarding is ONE-WAY.** Measured on QGC 5.0: telemetry streams out
> richly — 24 message types, ATTITUDE and HIGHRES_IMU at 250 Hz — but nothing
> sent back reaches the vehicle. Since reading a parameter requires a request to
> arrive at the board, **parameters cannot be read or written over a forwarded
> link at all**, only watched.
>
> What works: anything PX4 streams unprompted — `RC_CHANNELS` (so
> `map_switches.py --watch`), `HEARTBEAT` (so flight-mode changes), attitude,
> IMU, servo outputs.
>
> What does not: `preflight_audit.py`, `apply_baseline.py`,
> `set_flight_modes.py`, and the parameter half of `check_pixhawk.py`. Those
> need the USB port, which means quitting QGroundControl.
>
> The tools detect this and say so rather than reporting every value as `None`.

QGC also emits its own heartbeat (system 255) onto that link. The tools skip it
and latch onto the autopilot; a plain `wait_heartbeat()` would not, and would
then aim every request at QGC.

---

## Other flags

```bash
python3 tools/doctor.py --no-board     # laptop only, board not plugged in
python3 tools/doctor.py --udp          # via QGC MAVLink forwarding (14445)
python3 tools/doctor.py --device /dev/cu.usbmodem01   # skip auto-discovery
```

---

## When doctor.py is green, go deeper

`doctor.py` proves the machine and the link. These answer *how the aircraft is
programmed*:

```bash
./venv/bin/python tools/preflight_audit.py   # modes, failsafes, compass, baseline params
./venv/bin/python tools/check_rc.py          # live sticks + channel map audit
```

`preflight_audit.py` is the one that catches an unflyable configuration —
unassigned flight modes, a missing kill switch, an FMUv2 parameter that blocks
arming forever.

---

## Adding checks later

Sections are registered with a decorator, so a future phase is one function:

```python
@section("Companion computer")
def check_companion(rep, ctx):
    rep.ok("...")      # or rep.warn(...) / rep.bad(...) / rep.info(...)
```

`rep.bad()` sets the exit code. `ctx` carries state between sections
(`venv_python`, `serial_device`, `port_blocked`).

Next: [Step 1 — QGroundControl on your laptop](01-QGROUNDCONTROL.md)
