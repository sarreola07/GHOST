#!/usr/bin/env bash
# One-time setup for the G.H.O.S.T. bench tools.
#
#   bash setup.sh
#
# Creates the Python venv the tools run in. On Linux it also grants serial-port
# access and gets ModemManager out of the way (it grabs /dev/ttyACM* the moment
# a Pixhawk is plugged in, which looks like a dead board). macOS needs neither:
# there is no dialout group and no ModemManager, and the board appears as
# /dev/cu.usbmodem* with no permission dance.
set -euo pipefail
cd "$(dirname "$0")"

case "$(uname -s)" in
Darwin)
    echo "==> macOS detected — no serial permissions setup needed."
    echo "    The Pixhawk appears as /dev/cu.usbmodem* once plugged in."
    ;;
Linux)
    echo "==> Adding ${USER} to the 'dialout' group (needed to open /dev/ttyACM*)..."
    sudo usermod -aG dialout "${USER}"

    echo "==> Disabling ModemManager (it steals the Pixhawk's serial port)..."
    if systemctl list-unit-files 2>/dev/null | grep -q '^ModemManager.service'; then
        sudo systemctl mask --now ModemManager.service
        echo "    ModemManager masked."
    else
        echo "    ModemManager not installed — nothing to do."
    fi

    # Immediate access for this session, so you don't have to log out to test.
    for dev in /dev/ttyACM*; do
        [[ -e "${dev}" ]] || continue
        sudo setfacl -m "u:${USER}:rw" "${dev}" 2>/dev/null || sudo chmod a+rw "${dev}"
        echo "==> Granted this session access to ${dev}"
    done
    ;;
*)
    echo "==> Unrecognised OS ($(uname -s)) — creating the venv only."
    ;;
esac

echo "==> Creating the Python virtual environment..."
python3 -m venv venv

echo "==> Installing dependencies..."
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install -r requirements.txt -q

cat <<'DONE'

Done. With the Pixhawk plugged in over USB (props off, no battery):

    ./venv/bin/python tools/check_pixhawk.py      # link, firmware, sensors
    ./venv/bin/python tools/check_rc.py           # live FS-i6X stick values
    ./venv/bin/python tools/preflight_audit.py    # read-only health report

Close QGroundControl before running these — only one program can own the
serial port, and the loser sees silence rather than an error.
DONE

if [[ "$(uname -s)" == "Linux" ]]; then
    cat <<'LINUXNOTE'
Note: 'dialout' group membership becomes permanent after you log out and back
in (or reboot). Until then the setfacl above covers this session.
LINUXNOTE
fi
