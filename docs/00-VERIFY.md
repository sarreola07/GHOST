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

**Or leave QGC running and use its MAVLink forwarding.** In QGC:
Application Settings → General → MAVLink → *Enable MAVLink forwarding*, host
`127.0.0.1:14550`. Then:

```bash
python3 tools/doctor.py --udp
```

Both programs now read the board at once. The forwarded link is a copy, so it
stays read-only from these tools' point of view.

---

## Other flags

```bash
python3 tools/doctor.py --no-board     # laptop only, board not plugged in
python3 tools/doctor.py --udp          # via QGC MAVLink forwarding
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
