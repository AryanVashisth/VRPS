"""Turn the report page (built in static/report.js) into a PDF.

Chrome or Edge prints it headless, because they shape Hindi correctly; Edge ships with Windows.
Set VRPS_BROWSER to use another Chromium browser. Without one the page falls back to the print dialog.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TIMEOUT_S = 40
# Styles only: no scripts, no local files, no network. (Chrome's scriptEnabled=false also stops printing.)
HEAD = """<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">"""


def find_browser() -> str | None:
    roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    paths = [os.environ.get("VRPS_BROWSER")]
    paths += [str(Path(r) / p) for p in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
              for r in roots if r]
    paths += [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    paths.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((p for p in paths if p and Path(p).is_file()), None)


def html_to_pdf(html: str) -> bytes:
    browser = find_browser()
    if not browser:
        raise RuntimeError("Chrome or Edge not found")
    with tempfile.TemporaryDirectory(prefix="vrps_report_", ignore_cleanup_errors=True) as tmp:
        page, pdf = Path(tmp) / "report.html", Path(tmp) / "report.pdf"
        page.write_text(HEAD + html.removeprefix("<!doctype html>"), encoding="utf-8")
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
             f"--user-data-dir={Path(tmp) / 'profile'}",
             "--no-pdf-header-footer", f"--print-to-pdf={pdf}", page.as_uri()],
            timeout=TIMEOUT_S, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if not pdf.is_file():
            raise RuntimeError("the browser did not write the PDF")
        return pdf.read_bytes()
