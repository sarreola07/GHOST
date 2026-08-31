# G.H.O.S.T.

**G**uidance & **H**overing **O**ptical **S**ensing **T**echnology

A ground-up rebuild of the [`flight_test`](https://github.com/sarreola07/flight_test)
(Venator) hexacopter project on new hardware: an F450 quadcopter with a Pixhawk
2.4.8, flown and commanded from a laptop. Same destination — optical person
detection, autonomous hover/follow, and a long-range command link — but built in
clean, verifiable phases starting from a bare flight controller.

> **Where this comes from.** The predecessor project got to working LoRa command
> and control, bench-tested waypoint missions, and an OAK-D person tracker on a
> DJI F550 hexa. Everything worth keeping is documented in
> [docs/LINEAGE.md](docs/LINEAGE.md), including the traps that cost the most time
> the first go-round. Read that before you repeat any of it.

---

## Hardware

| Component | This build | Predecessor (`flight_test`) |
|---|---|---|
| Airframe | HAWK'S WORK F450 quad, 450 mm | DJI F550 hexa |
| Flight controller | Pixhawk 2.4.8 (FMUv2/FMUv3 class) | Pixhawk 2.4.8 |
| Firmware | PX4 **v1.13.3** (see note below) | PX4 v1.13.3 |
| Motors / ESCs | 4× 2212 brushless, 4× 20 A PWM ESC | 6× 2212, 6× 20 A |
| Propellers | 4× 9450 | 6× 9450 |
| Radio | **FlySky FS-i6X** + FS-iA6B receiver | — (none) |
| RC signal | **PPM** into `RC IN` (PX4 cannot read i-BUS) | — |
| Battery | 3S/4S LiPo via kit power module | 3S LiPo |
| GPS / compass | Kit M8N module (external mast) | M8N |
| SD card | Fresh card, **FAT32, ≤ 32 GB** | 8 GB stock |
| Companion computer | *(later phase)* Jetson Orin Nano | Jetson Orin Nano |
| Camera | *(later phase)* Luxonis OAK-D | OAK-D |
| Command link | *(later phase)* Heltec LoRa 915 MHz | Heltec LoRa 915 MHz |

> **Firmware version is not a free choice.** PX4 **v1.14 and newer removed the
> MPU6000 IMU driver**, which is the IMU on the Pixhawk 2.4.8. Boards flashed
> with v1.14+ hang at boot or report *"IMU not responding."* **v1.13.x is the
> last series that runs on this board.**
>
> QGroundControl's firmware dropdown has no per-version picker — "Standard
> Version (stable)" means today's stable, which is exactly the firmware that
> will not run here. You must download the v1.13.3 `.px4` file and flash it via
> **Custom firmware file...**. See
> [docs/02-PIXHAWK-SETUP.md §2.2](docs/02-PIXHAWK-SETUP.md#22-flash-px4-v1133--the-version-matters).

---

## Where you are: Phase 0

Everything below is done on **your laptop, on the bench, with no propellers
installed and no battery connected.** The drone does not need to be assembled.

```
Phase 0  ->  laptop: python3 tools/doctor.py   (verify the machine itself)
         ->  laptop: install QGroundControl
         ->  Pixhawk: fresh SD card, flash PX4 v1.13.3
         ->  QGC: airframe, sensor calibration, radio, flight modes, failsafes
         ->  verify from the command line with tools/doctor.py
```

Follow the guides in order:

| # | Guide | What you finish with |
|---|---|---|
| 0 | [docs/00-VERIFY.md](docs/00-VERIFY.md) | One command that checks the whole bench setup, and tells you which program is holding the serial port |
| 1 | [docs/01-QGROUNDCONTROL.md](docs/01-QGROUNDCONTROL.md) | QGC running locally, serial port permissions correct, ModemManager out of the way |
| 2 | [docs/02-PIXHAWK-SETUP.md](docs/02-PIXHAWK-SETUP.md) | SD card formatted, PX4 v1.13.3 flashed, airframe set, all sensors calibrated |
| 3 | [docs/03-RADIO-FS-I6X.md](docs/03-RADIO-FS-I6X.md) | FS-i6X bound, PPM output on, 6 channels mapped, flight modes + kill switch assigned |

Then confirm it independently of QGC:

```bash
bash setup.sh                               # venv + serial access, one time
python3 tools/doctor.py                     # START HERE — host, QGC, link, board
./venv/bin/python tools/preflight_audit.py  # modes, failsafes, baseline parameters
./venv/bin/python tools/check_rc.py         # live stick values from the FS-i6X
```

`doctor.py` is the single entry point: it verifies the laptop, finds the board,
names whatever is holding the serial port, and then runs `check_pixhawk.py`
against the vehicle. Run it first, always — see
[docs/00-VERIFY.md](docs/00-VERIFY.md).

`doctor.py` exiting `0` and `preflight_audit.py` showing no red lines is the
definition of "Phase 0 complete."

---

## Repository layout

```
GHOST/
├── docs/
│   ├── 00-VERIFY.md           step 0 — one command to verify the environment
│   ├── 01-QGROUNDCONTROL.md   step 1 — ground station on your laptop
│   ├── 02-PIXHAWK-SETUP.md    step 2 — SD card, firmware, airframe, calibration
│   ├── 03-RADIO-FS-I6X.md     step 3 — FS-i6X binding, PPM, channel map
│   ├── HARDWARE.md            bill of materials, wiring, port pinouts
│   ├── LINEAGE.md             what carried over from flight_test, and why
│   └── ROADMAP.md             the phase plan through autonomous follow
├── params/
│   └── ghost-f450-baseline.md the parameter set this build expects, with reasons
├── tools/
│   ├── doctor.py              ONE COMMAND — host, venv, QGC, port, board
│   ├── check_pixhawk.py       MAVLink link + firmware + telemetry check
│   ├── check_rc.py            live RC channel monitor / mapping audit
│   └── preflight_audit.py     read-only pre-flight health report
├── requirements.txt
└── setup.sh                   venv + dialout, one-time
```

Nothing in `tools/` ever arms the vehicle or sends a command that moves a motor.
They are read-only by design; anything that can spin a prop lands in a later
phase behind an explicit interlock.

---

## Safety rules for this project

Carried over from the predecessor, where they were learned the hard way:

1. **Props off** for every bench test, every firmware flash, and every
   calibration. Declare it out loud; the mission code will eventually enforce it.
2. **A kill switch is mapped before the first arm.** Not "later." See
   [docs/03-RADIO-FS-I6X.md](docs/03-RADIO-FS-I6X.md).
3. **Read-only tools stay read-only.** Diagnostics never arm.
4. **One owner per serial port.** QGC, `check_pixhawk.py`, and any future
   companion service all want `/dev/ttyACM0`. Only one can have it. Later
   phases front it with a MAVLink router.
5. **First flight is manual, outdoors, in Stabilized, with a full GPS fix**, even
   though the parameters allow arming without one.

---

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for the full plan. Short version:

| Phase | What | State |
|---|---|---|
| 0 | Ground station + Pixhawk bring-up (**you are here**) | 🔵 in progress |
| 1 | Airframe assembly, motor order + direction, ESC calibration | ⬜ |
| 2 | First manual RC flight (Stabilized, then Position) | ⬜ |
| 3 | Companion computer on TELEM2, MAVLink router | ⬜ |
| 4 | Optical sensing — OAK-D person detection over UDP | ⬜ |
| 5 | LoRa command & control link | ⬜ |
| 6 | Guided hover + autonomous follow (OFFBOARD) | ⬜ |
