"""Starts the real dashboard server for live_server.py: no Gemini key, no serial port, weather of Jodhpur."""
import json, sys
from common import *
p = next(q for q in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"] if q["district"] == "Jodhpur")
os.environ.update(VRPS_LAT=str(p["lat"]), VRPS_LON=str(p["lon"]))
sys.path.insert(0, str(PILOT / "dashboard"))
import app, uvicorn
os.environ.pop("GEMINI_API_KEY", None)      # verify.py loads dashboard/.env on import
uvicorn.run(app.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
