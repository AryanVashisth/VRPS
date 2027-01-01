"""pytest plugin for the project's own tests: only this computer can be reached, so no test can use Gemini or the web."""
import os, socket
_real = socket.socket.connect
def connect(self, address):
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"): raise OSError(f"blocked by the QA harness: {address[0]}")
    return _real(self, address)
socket.socket.connect = connect
os.environ.pop("GEMINI_API_KEY", None); os.environ["VRPS_SERIAL_AUTO"] = "0"
