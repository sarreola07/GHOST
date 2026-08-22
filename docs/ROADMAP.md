# G.H.O.S.T. roadmap

End goal: an F450 quadcopter that finds a person optically and holds station on
them, commanded from a laptop over a long-range link.

The ordering rule for this project: **nothing autonomous is built on a vehicle
that has not flown manually.** The predecessor built waypoint missions and
follow-me before the aircraft had ever been flown by hand, and every bench test
rested on assumptions the airframe had not yet earned.

## Status

| Phase | What | State |
|---|---|---|
| 0 | Ground station + Pixhawk bring-up | 🔵 **in progress** |
| 1 | Assembly, motor order/direction, ESC calibration | ⬜ |
| 2 | First manual flight — Stabilized, then Altitude, then Position | ⬜ |
| 3 | Companion computer + MAVLink router | ⬜ |
| 4 | Optical sensing — OAK-D person detection | ⬜ |
| 5 | LoRa command & control | ⬜ |
| 6 | Guided hover and autonomous follow | ⬜ |

---

## Phase 0 — bring-up *(current)*

Bench only, props off, USB power.

- [ ] QGroundControl installed, serial port free of ModemManager — [01](01-QGROUNDCONTROL.md)
- [ ] Fresh SD card, FAT32, PX4 writing logs to it — [02 §2.1](02-PIXHAWK-SETUP.md#21-the-sd-card-do-this-before-you-flash)
- [ ] PX4 **v1.13.3** flashed, FMUv3 if the bootloader allows — [02 §2.2](02-PIXHAWK-SETUP.md#22-flash-px4-v1133--the-version-matters)
- [ ] Airframe `4001`, vehicle reports QUADROTOR — [02 §2.3](02-PIXHAWK-SETUP.md#23-airframe-generic-quadcopter)
- [ ] Gyro / accel / level calibrated — [02 §2.4](02-PIXHAWK-SETUP.md#24-sensor-calibration)
- [ ] Baseline parameters set — [../params/ghost-f450-baseline.md](../params/ghost-f450-baseline.md)
- [ ] FS-i6X bound, PPM on, six channels mapped, kill switch tested — [03](03-RADIO-FS-I6X.md)
- [ ] `check_pixhawk.py`, `check_rc.py`, `preflight_audit.py` all clean

**Exit criterion:** `check_pixhawk.py` exits 0 and `preflight_audit.py` shows no
red lines with the board on the bench.

---

## Phase 1 — assembly and motor verification

- Build the F450 per the kit guide; ESC signal leads to `MAIN1..MAIN4`.
- **Props still off.** Verify motor order and direction with QGC's motor test
  sliders against the Quad X diagram in [02 §2.3](02-PIXHAWK-SETUP.md#23-airframe-generic-quadcopter).
- Fix direction by swapping any two of the three motor wires — not in software.
- Calibrate ESCs (QGC → Power → Calibrate ESCs), props off, battery connected.
- Mount the GPS mast, arrow forward. Re-run **compass calibration outdoors** on
  the assembled airframe, and re-run **Level Horizon** on the built frame.
- Calibrate the power module against a multimeter reading — [02 §2.7](02-PIXHAWK-SETUP.md#27-power-module).
- Balance props before they go on.

**Exit criterion:** all four motors spin in the correct direction at the correct
position, `preflight_audit.py` reports a healthy external compass and a 3D GPS
fix outdoors.

---

## Phase 2 — first manual flight

- Outdoors, open field, no people downrange, **Stabilized** mode.
- Arm, lift to about a metre, hover, land. Do not chase trim on the first hop.
- Then Altitude, then Position once GPS holds a fix.
- Once GPS and compass are proven, switch `NAV_RCL_ACT` from Land (`3`) to
  RTL (`2`) and set a sensible RTL altitude.
- Log review after every flight — the SD card is there for exactly this.

**Exit criterion:** stable hover in Position mode, RTL demonstrated, logs clean.

---

## Phase 3 — companion computer

- Jetson on `TELEM2` (`/dev/ttyTHS1` or `/dev/ttyTHS2`), baud matched to
  `SER_TEL2_BAUD` (921600).
- **MAVLink router from day one** (`mavlink-routerd`): one owner of the serial
  port, everything else over UDP. The predecessor hit this constraint repeatedly
  by not doing it up front.
- Rebuild the diagnostic tools against the UDP endpoint rather than the raw port.

---

## Phase 4 — optical sensing

- OAK-D in its own DepthAI environment, entirely separate from the flight venv.
- Publish the nearest person's `{x, y, z, conf}` in metres over local UDP.
- Consumers subscribe; the camera process never opens the flight controller's
  serial port. This separation is the single best structural decision in the
  predecessor — keep it.
- Telemetry display first. No flight coupling in this phase.

---

## Phase 5 — command & control link

- Heltec LoRa 915 MHz, half-duplex transparent bridge, both ends on the same
  SF/syncword.
- Start from the predecessor's `docs/PROTOCOL.md`: versioned newline-JSON,
  handshake, menu, ACK/retransmit — and its packet-size limit, which is real.
- Every command gated by the props interlock. Link-loss action decided and
  tested **before** it is needed, not after.

---

## Phase 6 — guided hover and follow

- OFFBOARD-mode velocity control from the companion computer.
- Hold a fixed standoff distance from the tracked person.
- Camera loss → hover. Link loss → RTL. Explicit STOP → land.
- Geofence radius and altitude cap set and tested first.

---

## Open decisions

1. Battery: 3S or 4S? Sets `BAT1_N_CELLS`, prop loading, and flight time.
2. Geofence radius and altitude cap for Phase 6.
3. Whether the Jetson from the predecessor moves onto this airframe or stays a
   bench development target.
4. Kill-switch behaviour in autonomous phases — does a LoRa STOP map to the same
   path as the physical switch?
