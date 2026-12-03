"""Serial monitor -> dashboard bridge.

Reads lines from a serial port (or a log file, or a replayed CSV) and forwards
them untouched to the console at /api/live/ingest. Parsing, quality gating and
prediction all happen in the console, so this script stays small and restartable.

Examples
  python serial_bridge.py --list
  python serial_bridge.py --port /dev/cu.usbmodem1101 --baud 9600
  python serial_bridge.py --port COM5 --baud 115200
  python serial_bridge.py --file "NPK LOG.csv" --source npk          # tail a saved log
  python serial_bridge.py --replay "../../Sensor logs/NPK LOG.csv" --speed 10

Only one program can own a serial port. Close Arduino Serial Monitor first: this
script echoes every line it reads, so it doubles as the monitor.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

HEARTBEAT_EVERY = 2.0
BACKLOG_MAX = 500


def post(url: str, payload: dict, timeout: float = 2.0) -> dict | None:
    """POST JSON; return the reply as a dict, or None if the console is unreachable."""
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read() or b"{}") if resp.status == 200 else None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def looks_like_header(text: str) -> bool:
    parts = [p.strip() for p in text.split(",")]
    if len(parts) < 2:
        return False
    for p in parts:
        try:
            float(p)
            return False
        except ValueError:
            pass
    return ":" not in text and "=" not in text


class Sender:
    """Forward lines; keep a bounded backlog while the console is unreachable."""

    def __init__(self, base: str, source: str, columns: list[str] | None) -> None:
        self.url = base.rstrip("/") + "/api/live/ingest"
        self.source, self.columns = source, columns
        self.backlog: deque = deque(maxlen=BACKLOG_MAX)
        self.sent = 0
        self.lines_read = 0
        self.last_beat = 0.0
        self.warned = False
        self.header: str | None = None
        self.resend_header = False

    def line(self, text: str) -> None:
        self.lines_read += 1
        if looks_like_header(text):
            self.header = text
        self.backlog.append(text)
        self.flush()

    def _send(self, text: str) -> dict | None:
        payload = {"line": text, "source": self.source}
        if self.columns:
            payload["columns"] = self.columns
        return post(self.url, payload)

    def flush(self) -> None:
        while self.backlog:
            if self.resend_header and self.header and self.backlog[0] != self.header:
                if self._send(self.header) is None:
                    return
            self.resend_header = False
            reply = self._send(self.backlog[0])
            if reply is None:
                self.resend_header = True  # the console may come back without our header
                if not self.warned:
                    print("  [bridge] console not reachable, buffering lines", file=sys.stderr)
                    self.warned = True
                return
            self.backlog.popleft()
            self.sent += 1
            self.warned = False

    def beat(self, state: str, port: str, baud: int | None = None, force: bool = False) -> None:
        now = time.time()
        if not force and now - self.last_beat < HEARTBEAT_EVERY:
            return
        self.last_beat = now
        self.flush()  # deliver anything buffered while the console was down
        reply = post(self.url, {"heartbeat": {
            "source": self.source, "port": port, "state": state,
            "lines_read": self.lines_read, "baud": baud,
        }}, timeout=1.0)
        if reply is None:
            self.resend_header = True
        elif self.header and reply.get("known_sources") is not None and self.source not in reply["known_sources"]:
            self._send(self.header)  # console restarted and forgot this device's header


def find_port() -> str | None:
    from serial.tools import list_ports
    ports = [p for p in list_ports.comports()
             if "bluetooth" not in p.device.lower() and "debug" not in p.device.lower()
             and "wlan" not in p.device.lower()]
    return ports[0].device if ports else None


def run_serial(sender: Sender, port: str, baud: int) -> None:
    import serial
    while True:
        target = port if port != "auto" else find_port()
        if not target:
            sender.beat("no_port", "auto", baud, force=True)
            print("  [bridge] no serial port found, retrying in 2 s")
            time.sleep(2)
            continue
        try:
            with serial.Serial(target, baud, timeout=1) as ser:
                print(f"  [bridge] open {target} @ {baud}")
                sender.beat("connected", target, baud, force=True)
                while True:
                    raw = ser.readline()
                    sender.beat("connected", target, baud)
                    if not raw:
                        sender.flush()
                        continue
                    text = raw.decode("utf-8", errors="replace").strip()
                    if text:
                        print(text)
                        sender.line(text)
        except serial.SerialException as exc:
            print(f"  [bridge] port error: {exc}. Reconnecting in 2 s")
            sender.beat("reconnecting", target, baud, force=True)
            time.sleep(2)


def run_file(sender: Sender, path: Path) -> None:
    """Follow a text log that another tool keeps appending to."""
    pos = 0
    while True:
        if not path.exists():
            sender.beat("waiting_for_file", str(path), force=True)
            time.sleep(1)
            continue
        size = path.stat().st_size
        if size < pos:
            pos = 0  # file was truncated or rotated
        with path.open("r", encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            for text in f:
                text = text.strip()
                if text:
                    print(text)
                    sender.line(text)
            pos = f.tell()
        sender.beat("tailing", str(path))
        time.sleep(0.5)


def run_replay(sender: Sender, path: Path, speed: float, loop: bool) -> None:
    lines = [l.strip() for l in path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    delay = 3.15 / max(speed, 0.01)  # logged NPK interval is about 3.15 s
    while True:
        for text in lines:
            print(text)
            sender.line(text)
            sender.beat("replay", str(path))
            time.sleep(delay)
        if not loop:
            sender.beat("replay_done", str(path), force=True)
            return


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--port", help="serial device, or 'auto'")
    ap.add_argument("--baud", type=int, default=9600)
    ap.add_argument("--file", type=Path, help="tail a log file instead of a port")
    ap.add_argument("--replay", type=Path, help="replay a saved CSV through the pipeline")
    ap.add_argument("--speed", type=float, default=1.0, help="replay speed multiplier")
    ap.add_argument("--loop", action="store_true", help="repeat the replay")
    ap.add_argument("--url", default="http://127.0.0.1:8765", help="console address")
    ap.add_argument("--source", default="serial", help="label; keeps CSV headers apart per device")
    ap.add_argument("--columns", help="comma list of column names for header-less CSV lines")
    args = ap.parse_args()

    if args.list:
        from serial.tools import list_ports
        for p in list_ports.comports():
            print(f"{p.device}\t{p.description}")
        return
    columns = [c.strip() for c in args.columns.split(",")] if args.columns else None
    sender = Sender(args.url, args.source, columns)
    try:
        if args.replay:
            run_replay(sender, args.replay, args.speed, args.loop)
        elif args.file:
            run_file(sender, args.file)
        elif args.port:
            run_serial(sender, args.port, args.baud)
        else:
            ap.error("give --port, --file or --replay (or --list)")
    except KeyboardInterrupt:
        print("\n  [bridge] stopped")


if __name__ == "__main__":
    main()
