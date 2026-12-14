#!/bin/bash
# Start the VRPS dashboard and open the NPK Automation page.
# Run from anywhere:  bash ~/Downloads/VRPS-pilot/pilot/dashboard/start_dashboard.sh
# Phone too (same Wi-Fi):  bash ~/Downloads/VRPS-pilot/pilot/dashboard/start_dashboard.sh --phone
# Stop with Ctrl+C.
cd "$(dirname "$0")" || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.14/bin/python3
[ -x "$PY" ] || PY=python3
if lsof -iTCP:8765 -sTCP:LISTEN >/dev/null 2>&1; then
  if [ "$1" = "--phone" ] && lsof -iTCP:8765 -sTCP:LISTEN -n -P | grep -q "127.0.0.1:8765"; then
    echo "The dashboard is already running, but only for this Mac (not reachable from a phone)."
    echo "Stop it first (Ctrl+C in its terminal, or: kill $(lsof -t -iTCP:8765 -sTCP:LISTEN)), then run this again with --phone."
    exit 1
  fi
  echo "Port 8765 is already in use: the dashboard may already be running."
  open "http://127.0.0.1:8765/#auto"
  exit 0
fi
# Free the Arduino port: only one program can read it. Stop anything else holding a USB
# serial port (HeliosIQ app, Arduino Serial Monitor, serial_bridge.py) so readings reach us.
shopt -s nullglob
USB_PORTS=(/dev/cu.usb* /dev/tty.usb* /dev/cu.wchusbserial* /dev/tty.wchusbserial*)
if [ ${#USB_PORTS[@]} -gt 0 ]; then
  HOLDERS=$(lsof -t "${USB_PORTS[@]}" 2>/dev/null | sort -u)
  for pid in $HOLDERS; do
    echo "Freeing Arduino port: stopping PID $pid ($(ps -o command= -p "$pid" | cut -c1-80))"
    kill "$pid" 2>/dev/null
  done
  [ -n "$HOLDERS" ] && sleep 1
fi
HOST=127.0.0.1
if [ "$1" = "--phone" ]; then
  # listen on the Wi-Fi network too, so a phone on the same Wi-Fi can open it (no password: home network only)
  HOST=0.0.0.0
  IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)
  export VRPS_PHONE=1 VRPS_PHONE_URL="http://${IP:-YOUR-MAC-WIFI-IP}:8765/#auto"  # shown on the website
  echo "=================================================================="
  echo " Phone (same Wi-Fi):  http://${IP:-YOUR-MAC-WIFI-IP}:8765/#auto"
  echo " Anyone on this Wi-Fi can open it. Use only on a trusted network."
  echo "=================================================================="
fi
( sleep 3 && open "http://127.0.0.1:8765/#auto" ) &
echo "Starting dashboard with $PY ... (Ctrl+C to stop)"
exec "$PY" -m uvicorn app:app --host "$HOST" --port 8765
