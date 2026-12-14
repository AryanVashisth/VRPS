"""Arduino Uno over USB: find the port, read NPK lines, feed the shared pipeline.

Runs in a background thread so the dashboard never freezes. Reconnects by
itself after the cable is pulled. The port is never hard-coded: it is found
from the USB IDs / names, or set with the VRPS_SERIAL_PORT environment variable.

Line formats understood (parser reused from live.py):
  Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag   (header, then rows)
  Herbal garden,14:09:38.135,19,27,55,1                         (rows, even if the header was missed)
  N: 19 P: 27 K: 55    or    N=19,P=27,K=55
  19,27,55                                                      (plain N,P,K)
  Nitrogen: 19 mg/kg  /  Phosphorous: 27 mg/kg  /  Potassium: 55 mg/kg   (one per line)

Only simulated serial data has been tested so far (see tests/). Physical
hardware has NOT been tested yet.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone

from live import LiveState
from pipeline import check_npk

log = logging.getLogger("vrps.arduino")

BAUD = int(os.environ.get("VRPS_SERIAL_BAUD", "9600"))
# USB vendor IDs: Arduino, Arduino.org, CH340 clones, FTDI, CP210x
KNOWN_VIDS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}
NAME_HINTS = ("usbmodem", "usbserial", "ttyacm", "ttyusb", "wchusbserial")
LOG_LAYOUT = ["Area", "Timestamp", "Nitrogen", "Phosphorous", "Potassium", "Quality Flag"]  # NPK LOG.csv
WINDOW = 5          # readings that must agree before a prediction
RETRY_SECONDS = 2


def find_arduino_port(ports) -> str | None:
    """Pick the Arduino from a list of pyserial ListPortInfo objects."""
    override = os.environ.get("VRPS_SERIAL_PORT")
    if override:
        return override
    for p in ports:
        if getattr(p, "vid", None) in KNOWN_VIDS:
            return p.device
    for p in ports:
        text = f"{p.device} {getattr(p, 'description', '')} {getattr(p, 'manufacturer', '')}".lower()
        if "bluetooth" in text:
            continue
        if any(h in text for h in NAME_HINTS) or "arduino" in text or "ch340" in text:
            return p.device
    return None


def _list_ports():
    from serial.tools import list_ports
    return list_ports.comports()


def _open_serial(port: str, baud: int):
    import serial
    ser = serial.Serial(port, baud, timeout=1)
    # Claim the port exclusively (TIOCEXCL): while the dashboard holds it, other programs
    # (HeliosIQ, Arduino Serial Monitor) get "Resource busy" instead of stealing lines.
    try:
        import fcntl
        import termios
        fcntl.ioctl(ser.fileno(), termios.TIOCEXCL)
    except (ImportError, AttributeError, OSError) as exc:  # Windows or unsupported
        log.debug("could not lock %s exclusively: %s", port, exc)
    return ser


def _is_settled(values: list[float]) -> bool:
    ordered = sorted(values)
    median = ordered[len(ordered) // 2]
    return ordered[-1] - ordered[0] <= max(2, 0.10 * abs(median))


class ArduinoReader:
    def __init__(self, pipeline, list_ports=_list_ports, open_serial=_open_serial, baud: int = BAUD,
                 on_line=None) -> None:
        self.pipeline = pipeline
        self.on_line = on_line  # on_line(text, columns): share every serial line (the Live feed uses it)
        self.list_ports = list_ports
        self.open_serial = open_serial
        self.baud = baud
        self.parser = LiveState(log=False)  # existing parser, used only for parsing
        self.thread: threading.Thread | None = None
        self.running = False
        self.state = "stopped"     # stopped | searching | connected | reconnecting
        self.port: str | None = None
        self.error: str | None = None
        self.reconnects = 0
        self.lines = 0
        self.bad_lines = 0
        self.last_line: str | None = None
        self.last_reading: dict | None = None
        self.last_reading_time: str | None = None
        self.window: deque = deque(maxlen=WINDOW)
        self.partial: dict = {}           # N/P/K collected across lines
        self.partial_area: str | None = None
        self.partial_flag: int | None = None
        self.last_predicted: tuple | None = None
        self.predictions = 0

    # ---- control --------------------------------------------------------
    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.state = "searching"
        self.thread = threading.Thread(target=self._run, name="arduino-reader", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.running = False
        if self.thread:
            self.thread.join(timeout=3)
        self.thread = None
        self.state, self.port = "stopped", None

    def status(self) -> dict:
        return {
            "state": self.state, "connected": self.state == "connected", "port": self.port,
            "baud": self.baud, "error": self.error, "reconnects": self.reconnects,
            "lines": self.lines, "bad_lines": self.bad_lines, "last_line": self.last_line,
            "last_reading": self.last_reading, "last_reading_time": self.last_reading_time,
            "predictions": self.predictions,
            "settling": f"{len(self.window)}/{WINDOW} stable readings",
        }

    # ---- background loop ------------------------------------------------
    def _run(self) -> None:
        while self.running:
            try:
                port = find_arduino_port(self.list_ports())
            except Exception as exc:  # noqa: BLE001
                port, self.error = None, f"port scan failed: {exc}"
            if not port:
                self.state, self.port = "searching", None
                self.error = self.error or "No Arduino found. Plug in the USB cable."
                time.sleep(RETRY_SECONDS)
                self.error = None
                continue
            try:
                with self.open_serial(port, self.baud) as ser:
                    self.state, self.port, self.error = "connected", port, None
                    log.info("Arduino connected on %s @ %s", port, self.baud)
                    while self.running:
                        raw = ser.readline()
                        if raw:
                            self.handle_line(raw.decode("utf-8", errors="replace"))
            except Exception as exc:  # noqa: BLE001  (unplugged, busy port, permission)
                if not self.running:
                    break
                self.state, self.error = "reconnecting", f"{type(exc).__name__}: {exc}"
                self.reconnects += 1
                log.warning("serial error on %s: %s; retrying in %ss", port, exc, RETRY_SECONDS)
                time.sleep(RETRY_SECONDS)

    # ---- one line of serial text ----------------------------------------
    def handle_line(self, text: str) -> dict | None:
        """Parse one line. Returns the saved prediction record when one is made."""
        text = text.strip().strip("\x00")
        if not text:
            return None
        parts = [x.strip() for x in text.split(",")]
        columns = None
        if "arduino" not in self.parser.headers:  # header not seen yet: use the known log layouts
            if len(parts) == len(LOG_LAYOUT):
                columns = LOG_LAYOUT
            elif len(parts) == 3:
                columns = ["Nitrogen", "Phosphorous", "Potassium"]
        try:
            return self._process_line(text, columns)
        finally:
            # shared AFTER NPK Automation has handled the line, so when the Live feed and the
            # module pages see the new reading, NPK Automation's prediction is already updated
            if self.on_line:
                try:
                    self.on_line(text, columns)
                except Exception:  # noqa: BLE001  (a Live feed problem must never stop NPK Automation)
                    log.exception("on_line callback failed")

    def _process_line(self, text: str, columns: list[str] | None) -> dict | None:
        self.lines += 1
        self.last_line = text[:120]
        try:
            parsed = self.parser.parse(text, "arduino", columns)
        except Exception:  # noqa: BLE001
            parsed = None
        if parsed and parsed.get("header"):
            return None
        npk = ("Nitrogen", "Phosphorous", "Potassium")
        if not parsed or not any(k in parsed["values"] for k in npk):
            self.bad_lines += 1
            return None
        # some sketches print N, P and K on separate lines: collect until all three arrived
        self.partial.update(parsed["values"])
        if parsed["area"]:
            self.partial_area = parsed["area"]
        if parsed["flag"] is not None:
            self.partial_flag = parsed["flag"]
        if not all(k in self.partial for k in npk):
            return None
        v, self.partial = self.partial, {}
        parsed = {"values": v, "area": self.partial_area, "flag": self.partial_flag}
        self.partial_flag = None
        reading = {"N": v["Nitrogen"], "P": v["Phosphorous"], "K": v["Potassium"], "flag": parsed["flag"],
                   "area": parsed["area"], "ph": v.get("ph"),
                   "temperature": v.get("Temperature"), "humidity": v.get("Humidity")}
        if check_npk(reading):  # flag 0, all zeros, out of range
            self.bad_lines += 1
            return None
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.last_reading, self.last_reading_time = {"N": reading["N"], "P": reading["P"], "K": reading["K"]}, now

        # predict only when the last WINDOW readings agree and differ from the last prediction
        if self.window and self.window[-1]["area"] != reading["area"]:
            self.window.clear()  # new Area label = probe moved: start a fresh window
        self.window.append(reading)
        if len(self.window) < WINDOW:
            return None
        cols = {key: [r[key] for r in self.window] for key in ("N", "P", "K")}
        if not all(_is_settled(vals) for vals in cols.values()):
            return None
        stable = {key: sorted(vals)[WINDOW // 2] for key, vals in cols.items()}
        key = (stable["N"], stable["P"], stable["K"])
        if key == self.last_predicted:
            return None
        self.last_predicted = key
        try:
            record = self.pipeline.process({**reading, **stable, "sensor_timestamp": now}, "Arduino")
        except Exception as exc:  # noqa: BLE001
            self.error = f"prediction failed: {exc}"
            log.exception("prediction from Arduino reading failed")
            return None
        self.predictions += 1
        return record
