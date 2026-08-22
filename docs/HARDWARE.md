# Hardware reference

## Bill of materials

| Item | Detail | Source |
|---|---|---|
| Frame | HAWK'S WORK F450, 450 mm wheelbase, integrated PDB in the lower plate | Kit |
| Motors | 4× 2212 brushless | Kit |
| ESCs | 4× 20 A, PWM signal | Kit |
| Props | 4× 9450 (2× CW, 2× CCW) | Kit |
| Flight controller | Pixhawk 2.4.8 (FMUv2 hardware ID; often FMUv3-capable) | Kit / separate |
| GPS + compass | M8N module on a mast | Kit |
| Power module | Voltage + current sense, 6-pin to `POWER` | Kit |
| Battery | 3S or 4S LiPo, XT60 | Kit |
| Radio | FlySky **FS-i6X** transmitter | Separate |
| Receiver | FlySky **FS-iA6B** — used in **PPM** mode | Separate |
| microSD | **≤ 32 GB, FAT32**, Class 10 | New for this build |
| USB cable | micro-USB, **data-capable** | — |

> Kit contents vary by set letter (A / B / C). Some ship with the Pixhawk, GPS
> and power module; some are frame + motors + ESCs only. Check what arrived
> before ordering gaps.

---

## Pixhawk 2.4.8 ports

| Port | Used for | Notes |
|---|---|---|
| `POWER` | Power module, 6-pin | Primary supply + battery voltage/current sense |
| `USB` | Bench setup, firmware flash | Powers the FMU but **not** the servo rail |
| `RC IN` | **FS-iA6B `CH1` (PPM)** | 3-pin: signal / +5 V / GND. Supplies 5 V to the receiver. |
| `SB` / SBUS out | unused | |
| `GPS` | M8N module, 6-pin | Position; the external compass rides the same module |
| `I2C` | External compass, if split out | |
| `TELEM1` | Telemetry radio (future) | 6-pin |
| `TELEM2` | **Companion computer (Phase 3)** | 6-pin; baud must match `SER_TEL2_BAUD` |
| `SWITCH` | Safety switch | **Keep it.** `CBRK_IO_SAFETY` stays at 0. |
| `BUZZER` | Audible arm/disarm/failsafe tones | Fit it — it tells you things the LED doesn't |
| `MAIN OUT 1-4` | **Motors 1-4** | See the Quad X diagram below |
| `MAIN OUT 5-8` | unused on this build | |
| `AUX OUT 1-6` | unused on this build | |
| microSD | Logs, missions (`dataman`), param backup | FAT32, ≤ 32 GB |

### TELEM1 / TELEM2 pinout (6-pin DF13)

```
1  VCC  +5 V        4  CTS
2  TX   (FC out)    5  RTS
3  RX   (FC in)     6  GND
```

Cross TX↔RX when wiring to a companion computer. Do not feed 5 V in from both
ends.

---

## Motor layout — Quad X

Viewed from **above**, nose forward:

```
        nose
     1         3          MAIN1 = front-right, spins CCW
       \     /            MAIN2 = rear-left,   spins CCW
        \   /             MAIN3 = front-left,  spins CW
         \ /              MAIN4 = rear-right,  spins CW
         / \
        /   \             Diagonal pairs share a direction.
     4         2          Props: CW props on CW motors.
```

Verify with QGC's motor-test sliders, **props off**, in Phase 1. Wrong direction
is fixed by swapping any two of a motor's three wires — never in software.

---

## Servo rail power

The Pixhawk does **not** power the servo rail itself. On this build the ESCs'
built-in 5 V BECs back-feed it, which is normal for a kit like this. Two
consequences:

- On **USB power alone the servo rail is dead** — motor tests need the battery.
- Multiple BECs on the same rail fight each other slightly. It works, and it is
  what the kit intends; if you ever swap to OPTO ESCs you must add a single BEC.

The `RC IN` port's 5 V comes from the FMU rail, not the servo rail, so the
**receiver does work on USB power** — which is what makes the whole of
[Step 3](03-RADIO-FS-I6X.md) a bench job.

---

## Power path

```
LiPo ──XT60──► Power module ──6-pin──► Pixhawk POWER
                    │
                    └──────────────► F450 PDB ──► 4× ESC ──► 4× motor
                                                    │
                                                    └─ BEC 5 V ─► servo rail
```

Never connect the battery with props on during any bench work in this repo.

---

## Serial device names on the laptop

| Path | Meaning |
|---|---|
| `/dev/ttyACM0` | The Pixhawk over USB. **Renumbers** on replug. |
| `/dev/serial/by-id/*PX4*` | Stable name for the same device — prefer this |
| `/dev/ttyTHS1`, `/dev/ttyTHS2` | Jetson UARTs, for `TELEM2` in Phase 3 |

Baud rate is ignored on USB CDC. It matters on `TELEM2`, where it must match
`SER_TEL2_BAUD`.
