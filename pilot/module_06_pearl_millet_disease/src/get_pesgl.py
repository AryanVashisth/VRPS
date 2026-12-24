"""Download the PESGL pearl millet photos used by train_cnn.py (v2.1) into data/external/pesgl/.

Source: "Image dataset of healthy and pathogen-affected pearl millet leaves with suggested control
measures", Zenodo record 17086194 (doi:10.5281/zenodo.17086194), licence CC BY 4.0.
Only images are extracted (the control-measure PDFs are skipped). The smut archive (230 MB) is not
downloaded: the model has no smut class.

    python3 src/get_pesgl.py
"""
from __future__ import annotations

import ssl
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data/external/pesgl"
RECORD = "https://zenodo.org/api/records/17086194/files/"
ARCHIVES = {
    "PESGL_healthy leaves.zip": "healthy",
    "PESGL_SCLPGR_Sclerospora graminicola.zip": "sclerospora_graminicola",
    "PESGL_PYRISP_ Pyricularia sp..zip": "pyricularia",
    "PESGL_DRECRO_exserohilum rostratum.zip": "exserohilum_rostratum",
}


def _context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def main() -> None:
    ctx = _context()
    for key, folder in ARCHIVES.items():
        out = DEST / folder
        if out.exists() and any(out.iterdir()):
            print(f"{folder}: already there")
            continue
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            z = Path(tmp) / "a.zip"
            print(f"downloading {key}")
            with urlopen(Request(RECORD + quote(key) + "/content"), timeout=120, context=ctx) as r, open(z, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            with zipfile.ZipFile(z) as a:
                for m in a.infolist():
                    name = Path(m.filename).name
                    if m.is_dir() or name.startswith(".") or "__MACOSX" in m.filename:
                        continue
                    if Path(name).suffix.lower() in (".jpg", ".jpeg", ".png"):
                        (out / name).write_bytes(a.read(m))
        print(f"{folder}: {len(list(out.iterdir()))} images")


if __name__ == "__main__":
    main()
