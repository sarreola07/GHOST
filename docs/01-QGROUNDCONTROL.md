# Step 1 — QGroundControl on your laptop

Goal: QGC launches, sees the Pixhawk over USB, and nothing else on the machine
is fighting for the serial port. **Do not connect a battery. Do not install
propellers.** The Pixhawk is powered by the USB cable alone for all of Phase 0.

---

## 1.1 Linux (Ubuntu 22.04 / 24.04 / 26.04)

### Free the serial port first

Ubuntu ships **ModemManager**, which probes every new serial device looking for
a cellular modem. When it grabs `/dev/ttyACM0` it does so for several seconds at
exactly the moment you plug in the Pixhawk — which shows up as QGC hanging on
"Connecting", or a firmware flash failing partway through. Get rid of it before
you do anything else:

```bash
sudo usermod -a -G dialout "$USER"        # permission to open /dev/ttyACM*
sudo apt-get remove modemmanager -y       # or: sudo systemctl mask --now ModemManager.service
sudo apt install -y libfuse2 libxcb-xinerama0 libxkbcommon-x11-0 libqt5gui5
```

> `libfuse2` is what lets an AppImage mount itself. On 24.04+ the package may be
> `libfuse2t64` — install whichever `apt` offers.

**Log out and log back in** (or reboot). Group membership does not apply to
already-running shells. Verify:

```bash
groups | grep -o dialout        # must print: dialout
```

### Install QGC

```bash
mkdir -p ~/qgc && cd ~/qgc
wget https://d176tv9ibo4jno.cloudfront.net/latest/QGroundControl-x86_64.AppImage
chmod +x QGroundControl-x86_64.AppImage
./QGroundControl-x86_64.AppImage
```

If that mirror is stale, grab the current link from the official page:
<https://docs.qgroundcontrol.com/master/en/qgc-user-guide/getting_started/download_and_install.html>

### Optional: a desktop launcher

The predecessor project installed user-level `.desktop` shortcuts rather than
system services — same pattern here, no sudo:

```bash
cat > ~/.local/share/applications/qgroundcontrol.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=QGroundControl
Comment=G.H.O.S.T. ground station
Exec=/home/USERNAME/qgc/QGroundControl-x86_64.AppImage
Terminal=false
Categories=Utility;
DESKTOP
sed -i "s|USERNAME|$USER|" ~/.local/share/applications/qgroundcontrol.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
```

---

## 1.2 Windows

1. Download the `.exe` installer from the QGC download page.
2. Install and run. Windows supplies the USB CDC driver automatically.
3. If the board is not detected, check Device Manager → Ports (COM & LPT) for
   **PX4 FMU** or a generic USB Serial Device. A yellow warning triangle means
   the driver did not bind — unplug, try a different USB port, and prefer a
   rear/motherboard port over a hub.

## 1.3 macOS

1. Download the `.dmg`, drag QGroundControl to Applications.
2. First launch: right-click → **Open** to get past Gatekeeper.
3. Grant the microphone/network permissions it asks for (QGC uses them for
   video and MAVLink UDP; deny them and the app still works for USB setup).

---

## 1.4 The USB cable is a real failure mode

The single most common "my Pixhawk is dead" report is a **charge-only micro-USB
cable**. Those have power lines only, no data lines — the board's LED lights up,
and nothing enumerates. Use a cable you have proven carries data.

Check what the machine actually sees, with the Pixhawk plugged in.

**Linux:**

```bash
lsusb | grep -i -E '26ac|3d robotics|px4'   # 26ac:0011 = PX4 FMU v2.x
ls -l /dev/ttyACM*                          # should list /dev/ttyACM0
ls -l /dev/serial/by-id/                    # stable name, survives replug
```

**macOS:**

```bash
ls -l /dev/cu.usbmodem*                     # the board, e.g. /dev/cu.usbmodem01
system_profiler SPUSBDataType | grep -i -A4 -E 'px4|fmu|3d robotics'
```

Nothing listed on either platform, with the board's LED lit, almost always means
a charge-only cable.

### Device naming, and why `cu.` matters on macOS

| Platform | Path | Note |
|---|---|---|
| Linux | `/dev/ttyACM0` | Renumbers on replug |
| Linux | `/dev/serial/by-id/*PX4*` | Stable — prefer this |
| macOS | `/dev/cu.usbmodem*` | **Use this one** |
| macOS | `/dev/tty.usbmodem*` | Do **not** use — see below |

macOS exposes every serial device twice. The `tty.*` "callin" device blocks on
open until the peer asserts DTR, so a script pointed at it looks like it has
hung rather than failing. The `cu.*` "callout" device opens immediately. The
tools in `tools/` pick `cu.*` automatically; if you ever pass `--device` by
hand, pass the `cu.` one.

There is no `by-id` equivalent on macOS, so the name can change between ports.
`find_fc()` in `tools/mavlink_common.py` tries `by-id` first, then `ttyACM*`,
then `cu.usbmodem*` — so it does the right thing on both platforms with no
flags.

---

## 1.5 First connection

1. Plug the Pixhawk into USB. **Wait ~30 seconds.** PX4 is booting; the port
   goes quiet before it starts answering.
2. Launch QGC. It should auto-connect and the top bar should populate.
3. A brand-new board with factory firmware may connect as ArduPilot, or not
   identify at all. That is fine — you are about to overwrite it in
   [Step 2](02-PIXHAWK-SETUP.md).

### If QGC will not connect

| Symptom | Cause | Fix |
|---|---|---|
| Stuck on "Connecting" | ModemManager holds the port | Remove/mask it (§1.1), replug |
| `Permission denied` on `/dev/ttyACM0` | Not in `dialout` yet | Log out and back in; `groups` must show `dialout` |
| No `/dev/ttyACM*` at all | Charge-only cable, or dead port | Swap cable, swap USB port |
| Connects then drops repeatedly | USB hub or underpowered port | Plug directly into the machine |
| Nothing after a flash | Board is in bootloader | Normal — QGC picks it up; leave it plugged in |

Do **not** run QGC and `tools/check_pixhawk.py` at the same time. Whichever
opens `/dev/ttyACM0` first owns it, and the other one silently sees no
heartbeat.

---

## Done when

- [ ] QGC launches without errors
- [ ] `groups` includes `dialout` (Linux)
- [ ] ModemManager removed or masked (Linux)
- [ ] `/dev/serial/by-id/` shows a PX4/FMU entry with the board plugged in
- [ ] QGC connects to the board over USB

Next: [Step 2 — SD card, firmware, and Pixhawk setup](02-PIXHAWK-SETUP.md)
