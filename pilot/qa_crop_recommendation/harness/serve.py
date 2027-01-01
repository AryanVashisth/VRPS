"""Starts the real dashboard server on a free port: no Gemini key, no serial port, coordinates of Jodhpur district."""
from common import *
os.environ.update(VRPS_LAT="26.28", VRPS_LON="73.02")
sys.path.insert(0, str(PILOT / "dashboard"))
import app, uvicorn
os.environ.pop("GEMINI_API_KEY", None)  # verify.py loads dashboard/.env on import
uvicorn.run(app.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
