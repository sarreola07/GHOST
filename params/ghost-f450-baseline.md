# Baseline parameter set — G.H.O.S.T. F450

Every parameter here exists for a reason. Set them in QGroundControl →
Vehicle Setup → **Parameters**, or load `ghost-f450-baseline.params` from that
page's tools menu.

> **Order matters.** Flash the firmware and select the airframe *first*
> ([Step 2](../docs/02-PIXHAWK-SETUP.md)). Choosing an airframe rewrites a large
> block of parameters and would undo anything set beforehand.

---

## Airframe

| Parameter | Value | Why |
|---|---|---|
| `SYS_AUTOSTART` | `4001` | Generic Quadcopter (Quad X). Set by picking the airframe in QGC; listed here so you can confirm it. **Not** `6001` — that is the predecessor's F550 hexa. |

---

## FMUv2 board quirks

| Parameter | Value | Why |
|---|---|---|
| `COM_CPU_MAX` | `-1` | PX4 v1.13 does not run `load_mon` on FMUv2, so the CPU-load preflight check never receives data and fails permanently with *"No CPU load information."* The board then refuses to arm and the message does not explain itself. `-1` disables that one check. |
| `SYS_BL_UPDATE` | `1`, once | Only if you are unlocking the 2 MB FMUv3 build. Set to 1, reboot the board, then reflash. It resets itself. |

---

## Arming and GPS

| Parameter | Value | Why |
|---|---|---|
| `COM_ARM_WO_GPS` | `1` | Permits arming without a 3D fix so bench work and early Stabilized flights are possible. It does **not** mean flying without GPS is a good idea — it means the FC will not block you during bring-up. |
| `EKF2_AID_MASK` | `1` | Fuse GPS into the estimator. Usually the default; confirm it. |

---

## Failsafe

| Parameter | Phase 0–1 | Phase 2+ | Why |
|---|---|---|---|
| `NAV_RCL_ACT` | `3` (**Land**) | `2` (RTL) | RC-loss action. RTL needs a trustworthy position estimate. Until GPS and the compass are proven in flight, a controlled descent is the safer failure. |
| `NAV_DLL_ACT` | `0` | set with the link | Datalink-loss action. Irrelevant until a telemetry or LoRa link exists (Phase 5). |
| `RC_FAILS_THR` | see below | | Throttle PWM below this = RC failsafe. Needed **only** if the FS-iA6B keeps emitting PPM when the transmitter is off — test it, do not assume. See [Step 3 §3.7](../docs/03-RADIO-FS-I6X.md#37-rc-loss-failsafe). |

---

## Safety switch — a deliberate difference

| Parameter | Value | Why |
|---|---|---|
| `CBRK_IO_SAFETY` | **`22027`** (bypassed) | Reversed on 2026-09-01, with the reason stated: the switch repeatedly denied arming in the field — `Arming denied! Press safety switch first` appears in three separate flight logs, costing 9–13 s per attempt and several aborted flights. The interlock was blocking flying more reliably than it was preventing accidents. **What this costs:** nothing physical now stands between a stick command and spinning motors, so props come off for every bench session without exception. Set back to `0` to restore the interlock. |

---

## RC mapping

Set by QGC's radio calibration; verify with `tools/check_rc.py`.

| Parameter | Value | |
|---|---|---|
| `RC_MAP_ROLL` | `1` | |
| `RC_MAP_PITCH` | `2` | |
| `RC_MAP_THROTTLE` | `3` | |
| `RC_MAP_YAW` | `4` | |
| `RC_MAP_FLTMODE` | `5` | SwC, 3-position |
| `RC_MAP_KILL_SW` | `6` | SwD. **Must not be 0.** |
| `COM_RC_IN_MODE` | `0` | RC only. `4` disables stick input entirely. |

Six PPM channels is the whole budget — see
[Step 3 §3.5](../docs/03-RADIO-FS-I6X.md#35-the-six-channel-budget) for why there
is no arm switch.

---

## Flight modes

| Parameter | Value | SwC position |
|---|---|---|
| `COM_FLTMODE1` | `8` — Stabilized | up |
| `COM_FLTMODE4` | `1` — Altitude | middle |
| `COM_FLTMODE6` | `2` — Position | down |

PX4 divides the mode channel into six slots; a 3-position switch lands on slots
1, 4 and 6. QGC's **Flight Modes** page sets these for you — the numbers are
here so `preflight_audit.py`'s output means something.

---

## Battery — set after assembly

| Parameter | Value |
|---|---|
| `BAT1_N_CELLS` | `3` or `4`, matching the pack |
| `BAT1_V_DIV` | computed by QGC from a multimeter reading |
| `BAT1_A_PER_V` | computed by QGC, or leave default |

Guessing the divider means the low-battery failsafe fires at the wrong voltage
in one direction or the other. Measure it.
