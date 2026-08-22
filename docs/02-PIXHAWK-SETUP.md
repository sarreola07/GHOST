# Step 2 — SD card, firmware, and Pixhawk setup

Still on the bench. **Props off. No battery. USB power only.**

---

## 2.1 The SD card (do this before you flash)

PX4 uses the microSD card for flight logs, mission storage (`dataman`), and
parameter backups. A missing or unreadable card gives you a board that boots,
appears to work, and then silently loses every mission you upload — so start the
project with a known-good card.

**Requirements:** FAT32, **32 GB or smaller**, Class 10 / U1 or better. Cards
larger than 32 GB default to exFAT, which PX4 cannot read; if you use one you
must force FAT32.

### Format on Linux

Find the card — check the size carefully, this command destroys data:

```bash
lsblk -o NAME,SIZE,TYPE,MOUNTPOINT,MODEL
```

Then, with `/dev/sdX` replaced by **your** card device (not a partition, and not
your system disk):

```bash
sudo umount /dev/sdX* 2>/dev/null
sudo parted /dev/sdX --script mklabel msdos mkpart primary fat32 1MiB 100%
sudo mkfs.vfat -F 32 -n PX4 /dev/sdX1
sync
```

### Format on macOS

First identify the card, and check the SIZE column against the card you inserted:

```bash
diskutil list
```

Look for an `(external, physical)` disk whose size matches. Note its identifier
— `disk4`, say. **Everything below destroys that disk.** Getting this wrong
targets your system drive, so confirm the size before continuing.

Then, with `N` replaced by your number:

```bash
diskutil eraseDisk FAT32 PX4 MBRFormat /dev/diskN
```

Three details, all of which people get wrong:

- Pass the **whole disk** (`/dev/disk4`), never a partition (`/dev/disk4s1`).
- `MBRFormat` is required. macOS defaults to GPT, which PX4 will not read.
- `PX4` is the volume label and must be uppercase — `diskutil` rejects lowercase
  labels for FAT32.

Verify:

```bash
diskutil info /dev/diskNs1 | grep -E 'File System|Partition Type|Volume Name'
```

You want `MS-DOS FAT32`. Then eject cleanly — pulling the card without this can
leave the filesystem dirty:

```bash
diskutil eject /dev/diskN
```

> **macOS clutter is harmless.** Once you mount the card again, macOS writes
> `.Spotlight-V100`, `.fseventsd`, and `._` files to it. PX4 ignores them
> entirely — do not go hunting for a way to stop it. If you want the card clean
> anyway: `mdutil -i off /Volumes/PX4`.

**Disk Utility instead of the terminal?** Open it, then **View → Show All
Devices** first — without that you only see the volume, not the device, and the
Scheme dropdown you need never appears. Select the top-level device, Erase,
Format **MS-DOS (FAT)**, Scheme **Master Boot Record**.

### Format on Windows

Right-click the drive → Format → File system **FAT32**, allocation unit 32 KB,
Quick Format. If FAT32 is not offered the card is > 32 GB — use a smaller card
or a tool that forces FAT32.

Insert the card into the Pixhawk **with the board unpowered**. The slot is on
the side; the card clicks in.

> **Verify it took.** After the board has booted once with the card in, PX4
> creates `/log` and `dataman` on it. Power down, pull the card, and check on
> your laptop that a `log/` directory exists. If the card is still empty after a
> boot, PX4 never mounted it — reformat or replace it. Do not proceed with a card
> PX4 cannot write to.

---

## 2.2 Flash PX4 v1.13.3 — the version matters

**Read this before you click anything.** PX4 **v1.14 and newer removed the
MPU6000 IMU driver**. The MPU6000 is the primary IMU on the Pixhawk 2.4.8. A
board flashed with v1.14+ will hang at boot or report *"IMU not responding"* and
refuse to arm, and the fix is flashing back down — so get it right the first
time.

**Target: PX4 v1.13.3** (the version the predecessor project flew on, and the
last series tested against this board).

### First, find out what is on it now

Plug the board in over USB, wait ~30 s for it to boot, and let QGC connect.
Then: hamburger menu → **Vehicle Setup** → **Summary**. The firmware and vehicle
type are in the summary tiles. (**Analyze Tools → MAVLink Inspector →
`AUTOPILOT_VERSION`** gives the same thing if the Summary page is ambiguous.)

Four outcomes, and what each means:

| What you see | Meaning | Do |
|---|---|---|
| PX4 **1.13.x** | Already correct | Nothing. Skip to §2.3. |
| PX4 **1.14 or newer** | Will not run properly on this board | Reflash **down** to 1.13.3 |
| **ArduPilot / ArduCopter** | Common on kit-supplied boards | Reflash to PX4 1.13.3 |
| Connects but no version, or won't connect at all | Could be firmware, could be the cable | [Step 1 §1.4](01-QGROUNDCONTROL.md#14-the-usb-cable-is-a-real-failure-mode) first, then reflash |

A board that arrives with ArduPilot is normal, not a fault — these kits are sold
for both stacks. Reflashing to PX4 is the same procedure either way.

> Reflashing **erases all parameters**. That is fine here: this is a new build
> with nothing worth keeping. It is also why §2.5's parameters come *after*
> flashing rather than before.

### You must use a custom firmware file — the dropdown cannot do this

QGC's **Advanced settings** dropdown offers exactly four choices:

- Standard Version (stable)
- Beta Testing (beta)
- Developer Build (master)
- **Custom firmware file...**

There is **no per-version picker**. "Standard Version" means *whatever PX4's
current stable is today* — which is far newer than 1.13.3 and is precisely the
firmware that will not run on this board. So for a Pixhawk 2.4.8 the custom-file
path is not a fallback, it is the only correct route.

### Download the firmware first

```bash
cd ~/Downloads
curl -LO https://github.com/PX4/PX4-Autopilot/releases/download/v1.13.3/px4_fmu-v2_default.px4
curl -LO https://github.com/PX4/PX4-Autopilot/releases/download/v1.13.3/px4_fmu-v3_default.px4
```

Get both. Which one you need depends on your board's bootloader, and you will
not know that until you try — see the FMUv2/FMUv3 section below.

### Flashing

1. **Unplug the Pixhawk.**
2. In QGC: hamburger menu → **Vehicle Setup** → **Firmware**.
3. QGC says *"Plug in your device via USB to start firmware upgrade."* Now plug
   it in. QGC catches the board in its bootloader window.
4. Select **PX4 Pro**, then tick **Advanced settings**.
5. In the dropdown choose **Custom firmware file...** and click **OK**.
6. Select **`px4_fmu-v2_default.px4`** in the file dialog. Start with v2 — it
   runs on every 2.4.8 regardless of bootloader.
7. Leave it alone until it finishes. **Do not unplug mid-flash.**

If QGC rejects the file with a board-ID mismatch, you picked the wrong variant
for this bootloader. That refusal is a safety net, not a failure — it is QGC
checking the board ID embedded in the `.px4` file against the connected board.
Try the other file.

### FMUv2 vs FMUv3 — the 1 MB / 2 MB question

The Pixhawk 2.4.8 is a Pixhawk-1-class board (hardware ID **FMUv2**). Early
FMUv2 silicon had an errata that limited it to **1 MB of flash**, so PX4's
FMUv2 build strips out modules to fit. Most 2.4.8 boards sold today have the
fixed 2 MB part and can run the **FMUv3** build with everything enabled — but
only after the factory bootloader is updated.

To unlock the full 2 MB, once v2 is flashed and the board boots:

1. QGC → **Parameters**, search `SYS_BL_UPDATE`, set it to **1**, save.
2. **Reboot the board** (unplug and replug). The bootloader rewrites itself.
3. Back to **Firmware**, and flash **`px4_fmu-v3_default.px4`** the same way.

If step 3 is refused with a board-ID mismatch, your board has the old silicon.
That is fine — everything in this project works on the v2 build. It just means
less headroom, and it makes §2.5's `COM_CPU_MAX` note more likely to bite.

**This step is optional.** If you would rather get flying and revisit it later,
stay on v2 and move on to §2.3.

### Confirm what you actually flashed

Vehicle Setup → **Summary** shows the firmware version, or from a terminal:

```bash
./venv/bin/python tools/check_pixhawk.py
```

It prints `[PASS] Firmware version: 1.13.3`. Anything starting `1.14` or higher
means go back and reflash.

---

## 2.3 Airframe: Generic Quadcopter

Vehicle Setup → **Airframe** → **Quadrotor X** → **Generic Quadcopter**
→ **Apply and Restart**.

That is `SYS_AUTOSTART = 4001`. It is the right choice for an F450 with ordinary
PWM ESCs. (There is a "DJI F450" entry, `4011`, but it presets timings for DJI's
own ESCs — not what is in the HAWK'S WORK kit.)

> The predecessor used `6001` (DJI F550 hexa). **Do not copy that value.** Six
> motor outputs on a four-motor airframe means two mixer outputs going nowhere
> and a control allocation that does not match the frame.

Motor numbering for Quad X, viewed from above, nose forward:

```
        nose
     1         3          1 = front-right   CCW
       \     /            2 = rear-left     CCW
        \   /             3 = front-left    CW
         \ /              4 = rear-right    CW
         / \
        /   \             MAIN1..MAIN4 on the Pixhawk servo rail
     4         2          match these numbers.
```

You will verify the actual wiring against this diagram in Phase 1, with props
off, using QGC's motor test sliders. Not now.

---

## 2.4 Sensor calibration

Vehicle Setup → **Sensors**. Do them in this order; each one wants the board
held still at the end.

| Calibration | Notes |
|---|---|
| **Gyroscope** | Board flat and completely still, ~10 s. |
| **Accelerometer** | Six orientations. Hold each one *steady* until QGC turns it green — near enough is not good enough here; a sloppy accel cal shows up later as drift in Position mode. |
| **Level Horizon** | Board (eventually the whole airframe) on a genuinely level surface. Re-do this after the frame is built. |
| **Compass** | **Do this outdoors, away from cars, rebar, laptops, and mains wiring.** Rotate through all axes as prompted. |

### Compass on a Pixhawk 2.4.8, specifically

This board has an internal magnetometer that sits next to the power traces and
is noisy in practice. Once the GPS mast is mounted, the external compass in the
M8N module is the one you want.

- Check what registered: `tools/preflight_audit.py` lists every `CAL_MAG*` with
  whether it is internal or external and whether it has real offsets.
- If calibration repeatedly fails, **disable the internal compass** and calibrate
  the external one alone (QGC → Sensors → Compass → set the internal one's
  priority to *Disabled*).
- The external compass's `CAL_MAG*_ROT` must match how the mast is physically
  oriented — arrow forward is `ROLL_0`. Get this wrong and the drone will
  toilet-bowl on its first Position-mode hover.

Compass calibration is done **after** the airframe is assembled and the GPS mast
is on it, since it calibrates the magnetic environment of the whole aircraft. It
is fine to run a first pass now on the bare board to confirm the sensor works.

---

## 2.5 Parameters this build needs

Set these in Vehicle Setup → **Parameters** (search by name, set, save). The
reasoning for each is in [../params/ghost-f450-baseline.md](../params/ghost-f450-baseline.md).

| Parameter | Value | Why |
|---|---|---|
| `SYS_AUTOSTART` | `4001` | Generic Quadcopter (set by §2.3, verify it) |
| `COM_CPU_MAX` | `-1` | **FMUv2 quirk.** PX4 v1.13 does not run `load_mon` on this board, so the CPU-load preflight check has no data and fails forever with *"No CPU load information."* `-1` disables that specific check. |
| `COM_ARM_WO_GPS` | `1` | Allows arming without a GPS fix, so you can fly manually in Stabilized before GPS is trusted. Does **not** mean fly without GPS outdoors — it means the FC won't block a bench/manual test. |
| `NAV_RCL_ACT` | `3` (Land) | RC-loss action. **Land** while there is no reliable GPS; switch to `2` (RTL) only once GPS and the compass are proven. RTL without a fix is a fast way to lose an aircraft. |
| `EKF2_AID_MASK` | `1` | Fuse GPS position into the estimator (default; confirm it). |
| `CBRK_IO_SAFETY` | **leave at `0`** | Keeps the physical safety switch active. The predecessor bypassed it with `22027`; on a fresh build keep the switch — it is the last mechanical thing standing between you and a spinning prop. |

Set battery parameters (`BAT1_N_CELLS`, voltage divider) in
[§2.7](#27-power-module) once you have the pack in hand.

---

## 2.6 Flight modes and failsafes

Radio must be bound first — that is [Step 3](03-RADIO-FS-I6X.md). Come back here
after it, or do Step 3 now and treat §2.6 as part of it. The short version:

- **Flight Modes** page: assign the 3-position switch. Position 1 = **Stabilized**,
  position 2 = **Altitude**, position 3 = **Position**. Stabilized must be
  reachable — it is the mode you fall back to when anything feels wrong.
- **Safety** page: set RC-loss to **Land** (matches `NAV_RCL_ACT=3` above), set a
  low-battery action, and set the RTL return altitude conservatively (30 m) for
  later.
- Map a **kill switch**. Details and channel budget in Step 3.

---

## 2.7 Power module

The kit's power module feeds the Pixhawk and measures pack voltage and current.
Calibrate it or the low-battery failsafe is guessing:

1. Vehicle Setup → **Power**.
2. Set **Number of Cells** to match the pack (3S or 4S — count the balance lead
   wires: 4 wires = 3S, 5 wires = 4S).
3. Measure the actual pack voltage with a multimeter, enter it in the
   "Measured voltage" box, and let QGC compute the divider.
4. Do the same for current if you have a clamp meter; otherwise leave the
   default amps-per-volt.

This needs a battery connected, so it happens after assembly — noted here so it
does not get skipped.

---

## 2.8 Verify from the command line

QGC is not the only witness. Close QGC (it holds the serial port), then:

```bash
cd ~/GHOST
bash setup.sh                              # one time: venv + serial access
./venv/bin/python tools/check_pixhawk.py
```

Expected on a healthy USB-powered bench board:

```
[PASS] Heartbeat from system 1 component 1
[INFO]   Autopilot: MAV_AUTOPILOT_PX4   Vehicle type: MAV_TYPE_QUADROTOR
[PASS] Firmware version: 1.13.3
[PASS] Battery: 0.00 V  (no battery / USB power only)
[INFO] No GPS_RAW_INT (normal if no GPS module is connected)
[PASS] Attitude: roll +0.3°  pitch -0.1°  yaw +91.4°
[PASS] Parameter read: SYS_AUTOSTART = 4001
```

Two things to actually check in that output:

- `MAV_TYPE_QUADROTOR`, **not** `MAV_TYPE_HEXAROTOR`. Hexa means the airframe is
  still on a `6xxx` preset.
- `SYS_AUTOSTART = 4001`.

Then the full read-only audit:

```bash
./venv/bin/python tools/preflight_audit.py
```

It walks sensor health, every registered compass, GPS, the flight-mode switch
map, and the failsafe settings. Red lines are work to do; work through them
before Phase 1.

---

## Done when

- [ ] SD card is FAT32 and PX4 has written a `log/` directory to it
- [ ] `check_pixhawk.py` prints firmware **1.13.3**
- [ ] Vehicle type reports **QUADROTOR**, `SYS_AUTOSTART = 4001`
- [ ] Gyro, accel, and level-horizon calibrations are green in QGC
- [ ] `COM_CPU_MAX = -1`, `COM_ARM_WO_GPS = 1`, `NAV_RCL_ACT = 3`
- [ ] `preflight_audit.py` shows no unhealthy sensors (GPS/compass may still be
      pending until the airframe is built)

Next: [Step 3 — FlySky FS-i6X radio](03-RADIO-FS-I6X.md)
