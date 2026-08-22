# Lineage — what G.H.O.S.T. inherits from `flight_test`

The predecessor repo, <https://github.com/sarreola07/flight_test> ("Venator"),
took a DJI F550 hexacopter with a Pixhawk 2.4.8 and a Jetson Orin Nano from bare
hardware to LoRa-commanded, bench-tested waypoint missions with an OAK-D person
tracker. This project rebuilds that on an F450 quad, keeping what worked and
fixing what did not.

---

## Carried over unchanged

| Thing | Why it stays |
|---|---|
| **PX4 v1.13.3** | Not a preference — it is the last PX4 series that runs on the Pixhawk 2.4.8's MPU6000 IMU. |
| **`check_pixhawk.py`** | Proves the MAVLink link without QGC. Catches "the board is fine, your cable isn't" in ten seconds. |
| **`check_rc.py`** | Live stick values + the actual `RC_MAP_*` PX4 is using. The only honest way to confirm a radio is wired right. |
| **`preflight_audit.py`** | Read-only health report: sensors, every compass, GPS, mode switch, failsafes. |
| **`by-id` serial detection** | `/dev/ttyACM0` renumbers on replug. Every tool resolves `/dev/serial/by-id/*PX4*` first. |
| **GCS heartbeat before waiting for one** | PX4 v1.13+ keeps the USB port silent until it hears MAVLink from the host. Wait for a heartbeat without sending one and you wait forever. |
| **Read-only diagnostics stay read-only** | Nothing in `tools/` arms, commands, or moves a motor. |
| **Props-off interlock as a first-class concept** | In the predecessor it was a runtime gate in `missions.py`. Same idea here from Phase 1. |
| **Camera as a separate process over UDP** | Kept DepthAI's environment out of the flight venv and kept the camera off the flight controller's serial port. Repeat this. |
| **Desktop launchers, not boot services** | Optional things get an icon. Only the command link earns a systemd unit. |

---

## Deliberately changed

| Predecessor | G.H.O.S.T. | Reason |
|---|---|---|
| `SYS_AUTOSTART = 6001` (DJI F550 hexa) | **`4001`** (Generic Quadcopter) | Four motors, not six. |
| `CBRK_IO_SAFETY = 22027` (safety switch bypassed) | **Left enabled** | The bypass was convenient on a bench and removed a mechanical safeguard. Keep the switch on a fresh build; bypass later only with a reason. |
| No radio — everything over LoRa or USB | **FS-i6X from day one** | A human with a kill switch is the failsafe you actually want during bring-up. LoRa comes after manual flight is proven. |
| Autonomy first, manual flight late | **Manual flight first** | The predecessor built waypoint upload and follow-me before ever flying the aircraft by hand. Bench-tested missions on an unflown airframe is a large stack of unverified assumptions. |
| Companion computer from the start | **Phase 3** | The Jetson solved problems the vehicle did not have yet. |

---

## Traps already paid for — do not pay again

1. **PX4 ≥ 1.14 bricks this board.** The MPU6000 driver was removed. The board
   hangs at boot or reports "IMU not responding." Pin v1.13.3.
2. **`COM_CPU_MAX` must be `-1`.** PX4 v1.13 does not run `load_mon` on FMUv2, so
   the CPU-load preflight check has no data and fails permanently with *"No CPU
   load information"* — the board simply refuses to arm and the message does not
   explain itself.
3. **The internal compass on a 2.4.8 is noisy.** It sits by the power traces.
   When calibration keeps failing, disable it and use the GPS mast alone.
4. **PX4 will not talk over USB until you talk first.** Send a GCS heartbeat, then
   wait for one. This cost real debugging time.
5. **One process owns the serial port.** QGC, a diagnostic script, and a
   background service cannot share `/dev/ttyACM0`. The second one gets silence,
   not an error. Stop the others, or run a MAVLink router.
6. **Ask the flight controller *why* it refused to arm.** The predecessor ended up
   relaying PX4's own `STATUSTEXT` ("FC says: ...") instead of printing a generic
   failure. Do that here from the start.
7. **Fit the message in the packet.** A LoRa menu grew to 284 bytes against a
   240-byte buffer and produced corruption that looked like a radio fault.
   Whatever the transport, check the size limit before blaming the link.
8. **Survive malformed input.** A corrupt LoRa packet crashed the client. Anything
   parsing bytes off a wire assumes they are garbage until proven otherwise.
9. **The venv does not survive a reinstall.** Keep `setup.sh` able to rebuild the
   whole environment from a fresh clone. The predecessor learned this moving to
   NVMe — see its `docs/REINSTALL.md`.

---

## Not carried over (yet)

The predecessor's LoRa C2 protocol (`c2_protocol.py`, `docs/PROTOCOL.md`), Jetson
server, GCS client, and Heltec firmware are all working code. They are **not**
copied in now — they belong to Phase 5, and porting them before the airframe
flies would repeat the ordering mistake above. When Phase 5 arrives, start from
that protocol document rather than from scratch: it already covers versioned
newline-JSON framing, handshake, menu, ACK/retransmit, and the packet-size limit
that bit it.
