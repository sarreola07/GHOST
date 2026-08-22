# Step 3 — FlySky FS-i6X radio

The FS-i6X is a good radio and a genuinely awkward one to pair with PX4. Read
§3.1 before you plug anything in; it is the part that trips up most builds.

**Props off for all of this.**

---

## 3.1 PX4 cannot read i-BUS

The FS-i6X ships with an **FS-iA6B** receiver whose headline feature is **i-BUS**
— a single-wire serial protocol carrying all channels. **PX4 does not support
i-BUS.** PX4's RC input handles PPM, S.BUS, DSM/Spektrum, SUMD and ST24. i-BUS is
not on that list, and the FS-iA6B does not do S.BUS.

(ArduPilot *does* support i-BUS. If you find a tutorial that wires the i-BUS port
straight to `RC IN` and it works, that tutorial is running ArduPilot. Ours is
PX4.)

So the route is **PPM**, and it has two consequences you have to design around:

1. **PPM output is disabled by default** on the FS-iA6B. You turn it on from the
   transmitter (§3.3).
2. **PPM on the FS-iA6B carries only 6 channels**, even though the FS-i6X can
   transmit 10. Your entire channel budget is six (§3.5).

If you later need more than six channels, the options are an **FS-iA10B**
receiver (10 channels, dedicated PPM pin) or an i-BUS→PPM converter board.
Neither is needed for this project.

---

## 3.2 Bind the receiver

1. Insert the **bind plug** (the small jumper in the kit) into the FS-iA6B's
   **`B/VCC`** port.
2. Power the receiver — plug its `CH1` servo lead into the Pixhawk's `RC IN`
   (the Pixhawk's 5 V rail feeds that port and is live on USB power), or use any
   5 V BEC. The receiver LED flashes fast.
3. On the FS-i6X: hold **OK** for 2 s to open the menu → **System** → **RX Bind**
   → confirm. The transmitter enters bind mode.
4. The receiver LED goes **solid** when bound.
5. Power the receiver down, **remove the bind plug**, power it back up. Solid LED
   = bound and receiving.

If the LED stays flashing, the bind plug was still in, or the receiver was too
close to the transmitter — move a metre or two apart and retry.

---

## 3.3 Turn on PPM output

This is the step people miss.

1. On the FS-i6X, hold **OK** for 2 s → **System** → **RX Setup**.
2. Select **PPM Output** and set it to **On**.
3. Hold **CANCEL** for 2 s to **save**. (Backing out without the long-press
   discards the change — the setting will look right on screen and not be
   written.)

With PPM enabled, the receiver's **`CH1` pin now outputs the PPM stream** for all
six channels. The other channel pins are no longer used.

### Wiring

```
FS-iA6B  CH1  ── signal ──►  Pixhawk  RC IN  signal
                 +5 V    ──►           +5 V
                 GND     ──►           GND
```

A standard 3-wire servo lead. Watch the orientation — the `RC IN` connector on a
2.4.8 is keyed, but the servo lead on the receiver side is not, and reversed
polarity will kill the receiver.

Do **not** also connect the i-BUS port. One signal path only.

---

## 3.4 Set up the model on the transmitter

Before calibrating in QGC, get the transmitter itself sane:

- **Model type:** an aeroplane/fixed-wing type, **not Heli**. Heli applies swash
  mixing and a throttle curve you do not want on a multirotor.
- **Mixes:** all off. `Functions` → check nothing is enabled that you did not set.
- **Throttle curve:** linear, no expo, endpoints at the extremes.
- **Trims:** centred. Sub-trims zero. PX4 calibrates the true centres itself;
  transmitter trim on top of that just moves your neutral point.
- **Throttle Cut:** off, unless you deliberately want it — it is not a substitute
  for the kill switch in §3.6.

### Assign the switches to channels 5 and 6

`Functions` → **Aux. channels**:

| Channel | Source | Purpose |
|---|---|---|
| Ch 5 | **SwC** (3-position) | Flight mode |
| Ch 6 | **SwD** (2-position) | Kill switch |

SwC being a 3-position switch is the reason it gets flight modes — three modes,
one switch, no mixing tricks.

---

## 3.5 The six-channel budget

Six channels is the whole allowance. Spend it like this:

| Ch | Function | PX4 parameter |
|---|---|---|
| 1 | Roll (aileron) | `RC_MAP_ROLL` |
| 2 | Pitch (elevator) | `RC_MAP_PITCH` |
| 3 | Throttle | `RC_MAP_THROTTLE` |
| 4 | Yaw (rudder) | `RC_MAP_YAW` |
| 5 | Flight mode (SwC, 3-pos) | `RC_MAP_FLTMODE` |
| 6 | **Kill switch** (SwD, 2-pos) | `RC_MAP_KILL_SW` |

There is no channel left for an arm switch or a separate RTL switch. That is a
deliberate trade: **the kill switch is worth more than either of them.** Arming
is done with the sticks (throttle low + yaw right); RTL is reachable by putting
the mode switch on a Position/RTL slot later, once GPS is trusted.

---

## 3.6 Calibrate in QGroundControl

1. Transmitter **on**, receiver powered, Pixhawk on USB.
2. QGC → Vehicle Setup → **Radio**.
3. If it says *"Turn on transmitter"* while the transmitter is clearly on, PPM
   is not reaching the board — go back to §3.3 and §3.1.
4. Click **Calibrate** and follow the prompts: it walks each stick to each
   extreme, then asks for switches. Move **every** switch through **every**
   position when prompted.
5. Reverse whichever channels QGC flags as backwards. Do the reversing **in QGC**,
   not on the transmitter — one source of truth.

Sanity check when done: throttle reads ~1000 at the bottom and ~2000 at the top;
roll, pitch and yaw sit near 1500 centred.

### Flight Modes

QGC → Vehicle Setup → **Flight Modes**. Set the mode channel to **5**, then:

| SwC position | Mode | Why |
|---|---|---|
| 1 (up) | **Stabilized** | Manual, self-levelling, no GPS needed. First-flight mode. |
| 2 (mid) | **Altitude** | Holds height, you fly the rest. |
| 3 (down) | **Position** | Full GPS position hold. Needs a solid 3D fix. |

On the same page, set the **Emergency Kill** switch to channel **6**.

> **Verify the kill switch before the first arm, with props off:** arm on the
> bench, flip SwD, and confirm the motors stop instantly and PX4 reports
> *Kill switch engaged*. A kill switch you have never tested is not a kill switch.

---

## 3.7 RC-loss failsafe

PX4 must be able to tell that the transmitter is gone. With PPM this needs a
moment's thought, because a receiver in failsafe may keep emitting a valid PPM
frame — which looks to PX4 like a pilot holding the sticks still.

**Find out which your receiver does.** With props off, board on USB, transmitter
on, run:

```bash
./venv/bin/python tools/check_rc.py --seconds 60
```

Turn the transmitter **off** partway through and watch:

- **Channels freeze or go to preset values, RC still "healthy"** → the receiver
  keeps transmitting in failsafe. You need the threshold below.
- **RC receiver goes unhealthy / channels drop to 0** → PX4 detects the loss on
  its own. Nothing more to configure.

### If the receiver keeps outputting

Set the transmitter's throttle failsafe to a value **below** your normal
throttle minimum (FS-i6X: **System → RX Setup → Failsafe**, select the throttle
channel, enable it, and capture a position below the normal low endpoint), then
tell PX4 where the boundary is:

| Parameter | Value | Meaning |
|---|---|---|
| `RC_FAILS_THR` | ~30–50 µs above the failsafe value, and clearly below your normal throttle minimum | Throttle below this = RC failsafe |

Then set the action:

| Parameter | Value | |
|---|---|---|
| `NAV_RCL_ACT` | `3` (**Land**) | While GPS is unproven. A controlled descent beats an RTL the estimator cannot fly. |
| | `2` (RTL) | Only once GPS and compass are verified in Phase 2. |

**Re-test after configuring.** Transmitter off, props off — PX4 must declare RC
loss. If it does not, you do not have a failsafe, whatever the parameters say.

---

## 3.8 Verify with `check_rc.py`

Close QGC, then:

```bash
./venv/bin/python tools/check_rc.py
```

It reports RC link health, prints the `RC_MAP_*` mapping PX4 is actually using,
draws live bars for all channels, and finishes with a summary of which channels
you moved. It sends nothing and never arms.

What you want to see:

- `[ OK ] RC receiver healthy`
- Throttle, roll, pitch, yaw mapped to channels 1–4, flight mode to 5, kill to 6
- `RC_MAP_KILL_SW = 6` — **not 0**
- At least 4 channels with a span over 100 in the movement summary
- `COM_RC_IN_MODE` = 0 (RC only). A value of 4 means stick input is disabled.

---

## Done when

- [ ] Receiver bound, solid LED, bind plug removed
- [ ] **PPM Output = On**, saved with the long CANCEL press
- [ ] `CH1` wired to `RC IN`, i-BUS not connected
- [ ] QGC radio calibration complete, throttle 1000↔2000, sticks centred at 1500
- [ ] SwC → ch5 → Stabilized / Altitude / Position
- [ ] SwD → ch6 → Emergency Kill, **tested on the bench with props off**
- [ ] RC-loss behaviour tested by switching the transmitter off, and `NAV_RCL_ACT = 3`
- [ ] `check_rc.py` shows a healthy link and the mapping above

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| QGC: "Turn on transmitter", transmitter is on | PPM output never enabled, or not saved | §3.3 — re-do and **hold CANCEL 2 s** |
| Same, PPM confirmed on | Wired to the i-BUS port instead of `CH1` | Move the lead to `CH1` |
| Receiver LED dark | No 5 V — Pixhawk unpowered, or reversed lead | Check polarity, power the board |
| Receiver LED flashing forever | Not bound, or bind plug still fitted | §3.2 |
| Only some channels move | Switches not assigned to ch5/ch6 | §3.4, Aux. channels |
| Channels 7+ expected but absent | PPM on the iA6B is 6 channels, full stop | §3.1 — use an FS-iA10B if you truly need more |
| Sticks reversed | Normal | Reverse in QGC, not on the transmitter |
| RC healthy with the transmitter off | Receiver holds output in failsafe | §3.7, `RC_FAILS_THR` |

---

Phase 0 ends here. Next up is Phase 1 — assembly, motor order and direction, and
ESC calibration. See [ROADMAP.md](ROADMAP.md).
