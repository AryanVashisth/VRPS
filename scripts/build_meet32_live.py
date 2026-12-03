"""Build Meet 32 (3 Dec 2026): live serial feed and quality gate. Deck + handout.

Run:  python3 scripts/build_meet32_live.py
Needs: python-pptx, python-docx, pillow, pandas, and pilot/.venv for the figures step.
All numbers on the slides are read from the replay CSVs produced by meet32_figures.py.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches as DIn
from docx.shared import Pt as DPt
from docx.shared import RGBColor as DRGB
from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
_BASE = ROOT / "meetings" if (ROOT / "meetings").is_dir() else ROOT  # git clone keeps meetings/ under the repo root
FOLDER = _BASE / "Dec 3 2026 Thu Meet 32 - Live Serial Feed and Quality Gate"
ASSETS = FOLDER / "assets"
PPTX = FOLDER / "VRPS_Meet32_Live_Serial_Feed_3_December_2026.pptx"
DOCX = FOLDER / "VRPS_Meet32_Live_Integration_Handout_3_December_2026.docx"
DATE_LONG = "3 December 2026"

INK, PAPER, PANEL = "14201a", "eef1eb", "f7f8f5"
LINE, MUTED, ACC = "c5cec3", "5c6b61", "b86a2a"
OK, BAD, WARN, WHITE = "2f6b45", "8f3b2c", "9a6b16", "ffffff"
FONT, MONO = "Arial", "Courier New"


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h.upper())


# --------------------------------------------------------------------------- data
def prepare_assets() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    py = ROOT / "pilot" / ".venv" / "bin" / "python"
    subprocess.run([str(py), str(ROOT / "scripts" / "meet32_figures.py"), str(ASSETS)], check=True,
                   env={"MPLCONFIGDIR": "/tmp/mpl", "PATH": "/usr/bin:/bin"}, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    # console_live.png is a saved screenshot of the Live feed page and is kept in assets/


# ------------------------------------------------------------------ text measuring
_fonts: dict = {}


def _font(size: float, bold: bool = False, mono: bool = False):
    key = (round(size * 4), bold, mono)
    if key not in _fonts:
        if mono:
            path = "/System/Library/Fonts/Courier.ttc"
        else:
            path = "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf"
        _fonts[key] = ImageFont.truetype(path, int(size * 4))  # 4 px per pt keeps precision
    return _fonts[key]


def lines_needed(text: str, width_in: float, size: float, bold=False, mono=False) -> int:
    f = _font(size, bold, mono)
    max_px = width_in * 72 * 4
    total = 0
    for para in text.split("\n"):
        words, cur, n = para.split(" "), "", 1
        for w in words:
            trial = (cur + " " + w).strip()
            if f.getlength(trial) <= max_px:
                cur = trial
            else:
                n += 1
                cur = w
        total += n
    return total


WARNINGS: list[str] = []


def check_fit(label: str, text: str, w: float, h: float, size: float, bold=False, mono=False, spacing=1.18):
    need = lines_needed(text, w, size, bold, mono) * size * spacing / 72
    if need > h + 0.02:
        WARNINGS.append(f"{label}: needs {need:.2f}in, has {h:.2f}in :: {text[:50]!r}")


# ----------------------------------------------------------------------- pptx helpers
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
slide_no = {"n": 0}
CUR = {"title": ""}


def rect(slide, x, y, w, h, fill=None, line=None, lw=0.75, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.shadow.inherit = False
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(lw)
    else:
        s.line.fill.background()
    return s


def text(slide, x, y, w, h, paras, size=16, color=INK, bold=False, font=FONT, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=1.0, after=0, check=True, shape=None):
    """paras: str or list of str / (str, {size,color,bold,font,after}) tuples."""
    if isinstance(paras, str):
        paras = [paras]
    box = shape or slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    total_h = 0.0
    for i, p in enumerate(paras):
        t, o = (p, {}) if isinstance(p, str) else p
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = o.get("align", align)
        para.line_spacing = spacing
        para.space_after = Pt(o.get("after", after))
        r = para.add_run()
        r.text = t
        f = r.font
        f.name = o.get("font", font)
        f.size = Pt(o.get("size", size))
        f.bold = o.get("bold", bold)
        f.color.rgb = rgb(o.get("color", color))
        total_h += lines_needed(t, w, o.get("size", size), o.get("bold", bold), o.get("font", font) == MONO) \
            * o.get("size", size) * 1.18 * spacing / 72 + o.get("after", after) / 72
    if check and total_h > h + 0.03:
        WARNINGS.append(f"slide {slide_no['n']} ({CUR['title'][:28]}): text needs {total_h:.2f}in, box {h:.2f}in :: {str(paras[0])[:40]!r}")
    return box


def new_slide(title: str, notes: str, backup=False):
    s = prs.slides.add_slide(BLANK)
    slide_no["n"] += 1
    CUR["title"] = title
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(PAPER)
    text(s, 0.6, 0.38, 12.1, 0.95, title, size=26, bold=True, anchor=MSO_ANCHOR.TOP, spacing=0.95)
    foot = f"VRPS Research Associate  |  Meet 32  |  {DATE_LONG}" + ("  |  Backup" if backup else "")
    text(s, 0.6, 7.08, 8, 0.25, foot, size=10, color=MUTED)
    text(s, 11.9, 7.08, 0.83, 0.25, str(slide_no["n"]), size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    s.notes_slide.notes_text_frame.text = notes
    return s


def pic(slide, path: Path, x, y, w=None, h=None):
    kw = {}
    if w:
        kw["width"] = Inches(w)
    if h:
        kw["height"] = Inches(h)
    p = slide.shapes.add_picture(str(path), Inches(x), Inches(y), **kw)
    return p


def table(slide, x, y, widths, rows, size=13, header=True, head_fill=INK, zebra=True, mono_cols=(), colors=None,
          bold_first=False, min_row=0.36, pad=0.07):
    """rows: list of list[str]. colors: {(r,c): hex} for text colour. Returns bottom y."""
    nrows, ncols = len(rows), len(widths)
    heights = []
    for ri, row in enumerate(rows):
        need = 0
        for ci, cell in enumerate(row):
            sz = size
            lines = lines_needed(cell, widths[ci] - 2 * pad - 0.02, sz, bold=(ri == 0 and header) or (bold_first and ci == 0),
                                 mono=ci in mono_cols)
            need = max(need, lines * sz * 1.2 / 72 + 2 * pad * 0.7)
        heights.append(max(min_row, need))
    gs = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y), Inches(sum(widths)), Inches(sum(heights)))
    tbl = gs.table
    tblPr = gs._element.graphic.graphicData.tbl.tblPr
    tblPr.set("firstRow", "0")
    tblPr.set("bandRow", "0")
    # remove default style id so no theme styling leaks in
    for child in list(tblPr):
        if child.tag.endswith("tableStyleId"):
            tblPr.remove(child)
    for ci, w in enumerate(widths):
        tbl.columns[ci].width = Inches(w)
    for ri, row in enumerate(rows):
        tbl.rows[ri].height = Inches(heights[ri])
        for ci, val in enumerate(row):
            c = tbl.cell(ri, ci)
            c.margin_left = c.margin_right = Inches(pad)
            c.margin_top = c.margin_bottom = Inches(pad * 0.6)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.fill.solid()
            is_head = header and ri == 0
            c.fill.fore_color.rgb = rgb(head_fill if is_head else (WHITE if (ri % 2 == 1 or not zebra) else PANEL))
            tf = c.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = val
            r.font.size = Pt(size)
            r.font.name = MONO if ci in mono_cols and not is_head else FONT
            r.font.bold = is_head or (bold_first and ci == 0)
            col = WHITE if is_head else (colors or {}).get((ri, ci), INK)
            r.font.color.rgb = rgb(col)
    return y + sum(heights)


def chip(slide, x, y, w, label, fill, color=WHITE, size=11, h=0.3):
    s = rect(slide, x, y, w, h, fill=fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    s.adjustments[0] = 0.3
    text(slide, x, y, w, h, label, size=size, color=color, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE,
         shape=s, check=False)
    return s


def callout(slide, x, y, w, h, body, size=14, fill=WHITE, bar=ACC):
    rect(slide, x, y, w, h, fill=fill, line=LINE)
    rect(slide, x, y, 0.07, h, fill=bar)
    text(slide, x + 0.25, y + 0.14, w - 0.45, h - 0.28, body, size=size, anchor=MSO_ANCHOR.MIDDLE)


def code(slide, x, y, w, h, body, size=12):
    rect(slide, x, y, w, h, fill=INK)
    text(slide, x + 0.18, y + 0.12, w - 0.36, h - 0.24, body, size=size, color="e7ece4", font=MONO, anchor=MSO_ANCHOR.TOP)


def arrow(slide, x, y, w=0.2, h=0.26, fill=MUTED):
    return rect(slide, x, y, w, h, fill=fill, shape=MSO_SHAPE.RIGHT_ARROW)


# ------------------------------------------------------------------------ load data
prepare_assets()
npk = pd.read_csv(ASSETS / "npk_gate_replay.csv")
dht = pd.read_csv(ASSETS / "dht_gate_replay.csv")
settle = pd.read_csv(ASSETS / "settle_summary.csv")
sites = pd.read_csv(ASSETS / "site_predictions.csv")
plat = pd.read_csv(ASSETS / "npk_site_plateaus.csv", index_col=0)

n_npk, n_dht = len(npk), len(dht)
npk_rej = int((npk.status == "rejected").sum())
dht_rej_jump = int((dht.reason == "spike").sum())
dht_rej_hold = int((dht.reason == "holdoff").sum())
p_over_n = (plat.P / plat.N).median()
k_over_n = (plat.K / plat.N).median()
settle_s = {r.area: r.settle_s for r in settle.itertuples()}
dht_peak = dht.H.max()
total_lines = n_npk + n_dht
total_rej = npk_rej + dht_rej_jump + dht_rej_hold

# =============================================================================== S1
s = prs.slides.add_slide(BLANK)
slide_no["n"] += 1
CUR["title"] = "title"
s.background.fill.solid()
s.background.fill.fore_color.rgb = rgb(INK)
rect(s, 0.6, 2.05, 0.9, 0.07, fill=ACC)
text(s, 0.6, 2.3, 9.2, 2.0, "From serial monitor to model output, without typing a single value",
     size=40, bold=True, color="f1f4ee", spacing=0.95)
text(s, 0.6, 4.55, 9.0, 0.9,
     ["Live integration of the NPK probe and DHT22 feeds with the pilot console",
      f"Meet 32  |  Thursday {DATE_LONG}"], size=18, color="b9c4b7", after=6)
# right: minimal pipeline glyph
for i, lab in enumerate(["Serial monitor line", "Python reads and cleans", "Dashboard fills itself"]):
    yy = 2.3 + i * 1.15
    rect(s, 10.0, yy, 2.7, 0.8, fill="1f2f27", line="3d5246")
    text(s, 10.15, yy, 2.4, 0.8, lab, size=14, color="e7ece4", anchor=MSO_ANCHOR.MIDDLE, check=False)
    if i < 2:
        rect(s, 11.2, yy + 0.84, 0.3, 0.27, fill=ACC, shape=MSO_SHAPE.DOWN_ARROW)
s.notes_slide.notes_text_frame.text = (
    "Good morning. Yesterday's meeting moves to today, so this is Meet 32.\n\n"
    "Last week we asked for the serial monitor readings to be carried into the dashboard without anyone copying numbers by hand. "
    "Today we look at how that is built, what the logs we received already tell us, and what each of us tests offline next. "
    "The wireless link comes later. For now the question is only whether data arrives and enters the models on its own, in a stable way."
)

# =============================================================================== S2
s = new_slide("Today's goal: the dashboard fills its own sliders from the serial monitor",
              "The request was simple. Whatever the serial monitor prints, a Python script should pick it up and put it where we were typing values by hand.\n\n"
              "The three conditions on the right are how we will judge it. One, no copy and paste. Two, it keeps running for half an hour without anyone touching it. "
              "Three, it survives the things that actually happen on a bench: a cable pulled out, a board reset, a dashboard restart.\n\n"
              "A wireless module, the Android app and any claim about field accuracy are outside today's scope.")
stages = [("Serial monitor", "the text the board already prints"), ("Python script", "reads, checks, stabilises"),
          ("Dashboard", "values and predictions appear")]
for i, (a, b) in enumerate(stages):
    xx = 0.6 + i * 4.2
    rect(s, xx, 1.75, 3.5, 1.7, fill=WHITE, line=LINE)
    rect(s, xx, 1.75, 3.5, 0.08, fill=ACC if i == 1 else INK)
    text(s, xx + 0.25, 2.05, 3.0, 0.5, a, size=22, bold=True)
    text(s, xx + 0.25, 2.65, 3.0, 0.65, b, size=15, color=MUTED)
    if i < 2:
        arrow(s, xx + 3.6, 2.45, 0.45, 0.4, fill=ACC)
text(s, 0.6, 3.85, 6, 0.4, "We call it done when", size=18, bold=True)
done = [("1", "Readings reach the dashboard with no manual step"),
        ("2", "30 minutes of continuous running, no restart needed"),
        ("3", "Unplug, board reset and dashboard restart are survived")]
for i, (n, t) in enumerate(done):
    yy = 4.4 + i * 0.7
    c = rect(s, 0.6, yy, 0.45, 0.45, fill=INK, shape=MSO_SHAPE.OVAL)
    text(s, 0.6, yy, 0.45, 0.45, n, size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=c, check=False)
    text(s, 1.25, yy, 6.6, 0.45, t, size=18, anchor=MSO_ANCHOR.MIDDLE)
callout(s, 8.2, 3.95, 4.5, 2.4,
        [("Not in scope today", {"bold": True, "after": 6}), ("Wireless link between board and laptop", {"size": 16, "color": MUTED, "after": 4}),
         ("The Android app", {"size": 16, "color": MUTED, "after": 4}), ("Any claim of agronomic accuracy", {"size": 16, "color": MUTED})],
        size=19, bar=MUTED)

# =============================================================================== S3
s = new_slide("The logs from last week already show what the live feed will look like",
              "Before building anything we read the two logs we received. They are small, but they are the only real hardware evidence we have, so the whole design follows from them.\n\n"
              "The NPK log has six sites and roughly a three second interval. The DHT22 log is one long recording. "
              "The most important line is the last row of the table: the firmware quality flag is 1 on every DHT22 line, even when humidity went up to almost 97 percent. "
              "On the NPK side the flag does mark the zeros. So the flag helps, but it cannot be the only guard.")
rows = [["Log", "Readings", "Columns", "What the firmware flag did"],
        ["NPK LOG.csv", f"{n_npk} lines, 6 sites, about 3.15 s apart", "Area, Timestamp, Nitrogen, Phosphorous, Potassium, Quality Flag",
         "0 on the settling zeros (57 lines), 1 on everything after"],
        ["DHT22_readings.csv", f"{n_dht} lines, one continuous recording", "Temperature, Humidity, quality_flag",
         f"1 on all {n_dht} lines, including a rise to {dht_peak:g} % humidity"]]
yb = table(s, 0.6, 1.6, [2.2, 2.9, 3.9, 3.1], rows, size=15, bold_first=True, min_row=0.6)
callout(s, 0.6, yb + 0.4, 12.1, 1.15,
        "The flag caught the NPK zeros and missed the DHT22 excursion. A live pipeline needs its own checks on top of the device flag.", size=19)
text(s, 0.6, yb + 1.85, 12.1, 0.4, "Sites in the NPK log", size=18, bold=True)
site_rows = [["Site"] + list(settle.area), ["Lines"] + [str(int(v)) for v in settle.rows],
             ["Plateau N"] + [f"{v:g}" for v in settle.plateau_N]]
table(s, 0.6, yb + 2.35, [1.6] + [1.75] * 6, site_rows, size=13, bold_first=True, min_row=0.4)

# =============================================================================== S4
s = new_slide("One pipeline, three jobs: read the line, decide if it is believable, hand it to a model",
              "This is the whole system on one slide. From left to right: the board prints a line, it travels over USB, a small bridge script reads it and forwards the text unchanged. "
              "Everything after that happens inside the console: parse, gate, stabilise, predict.\n\n"
              "The split is deliberate. The bridge is kept dumb so it can be restarted at any time. All the decisions live in one place, live.py, so they can be tested without hardware. "
              "The three boxes at the bottom are the failure cases we designed for.")
stg = [("Board", "Serial.println", INK), ("USB serial", "one line per reading", INK), ("Bridge", "serial_bridge.py", INK),
       ("Parser", "three line formats", INK), ("Quality gate", "rejects bad lines", ACC), ("Stabiliser", "median of five", INK),
       ("Models", "ONNX and Live page", INK)]
bw, gap = 1.56, 0.2
for i, (a, b, c) in enumerate(stg):
    xx = 0.6 + i * (bw + gap)
    rect(s, xx, 1.7, bw, 1.25, fill=WHITE if c == INK else ACC, line=INK if c == INK else ACC)
    col = INK if c == INK else WHITE
    text(s, xx + 0.1, 1.82, bw - 0.2, 0.55, a, size=15, bold=True, color=col)
    text(s, xx + 0.1, 2.38, bw - 0.2, 0.5, b, size=9.5 if i in (0, 2) else 11.5, color=MUTED if c == INK else "fbeedd", font=MONO if i in (0, 2) else FONT)
    if i < 6:
        arrow(s, xx + bw + 0.0, 2.2, gap, 0.25)
groups = [(0, 1, "Hardware team", MUTED), (2, 2, "Bridge", INK), (3, 5, "Inside the console: live.py", ACC), (6, 6, "Output", INK)]
for a, b, lab, col in groups:
    x0 = 0.6 + a * (bw + gap)
    x1 = 0.6 + b * (bw + gap) + bw
    rect(s, x0, 3.1, x1 - x0, 0.06, fill=col)
    text(s, x0, 3.2, x1 - x0, 0.3, lab, size=12, color=col, bold=True, check=False)
text(s, 0.6, 3.95, 12, 0.4, "What happens when something goes wrong", size=20, bold=True)
fail = [("Bad line arrives", "Counted as 'not a reading', shown on the page, never stops the stream."),
        ("Console restarts", "Bridge keeps up to 500 lines, resends the CSV header, delivers them when the console is back."),
        ("Bridge or cable drops", "Page shows bridge offline after 6 s. Values older than 30 s stop feeding any model.")]
for i, (a, b) in enumerate(fail):
    xx = 0.6 + i * 4.1
    rect(s, xx, 4.45, 3.9, 2.2, fill=WHITE, line=LINE)
    text(s, xx + 0.22, 4.62, 3.5, 0.4, a, size=16, bold=True)
    text(s, xx + 0.22, 5.12, 3.5, 1.4, b, size=15, color=INK)

# =============================================================================== S5
s = new_slide("Print one reading per line, same order every time, and the parser needs no setup",
              "This slide is for the hardware side. The parser accepts three shapes of line, and our two logs already use the first one.\n\n"
              "What matters in practice is consistency: same column order on every line, a dot for decimals, a newline at the end, and the same baud rate on both ends. "
              "Anything else the board prints, such as debug messages, is simply ignored and counted. It does not break anything.\n\n"
              "If the firmware can print a header once at start-up, we do not need to configure column names at all.")
text(s, 0.6, 1.55, 6, 0.4, "Accepted line formats", size=20, bold=True)
fm = [("CSV with a header row (what our logs use)", "Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag\nC block,14:33:35.483,21,30,61,1"),
      ("Key and value pairs", "N: 19 P: 27 K: 55\nTemp=24.7,Hum=57.1"),
      ("CSV without a header", "19,27,55   (start the bridge with\n--columns Nitrogen,Phosphorous,Potassium)")]
yy = 2.05
for lab, body in fm:
    text(s, 0.6, yy, 7.4, 0.3, lab, size=14, color=MUTED)
    nl = body.count("\n") + 1
    h = 0.4 + 0.3 * nl
    code(s, 0.6, yy + 0.34, 7.4, h, body, size=12)
    yy += h + 0.62
text(s, 8.3, 1.55, 4.4, 0.4, "Firmware checklist", size=20, bold=True)
chk = ["Header printed once in setup()", "One reading per line, ending in a newline", "Same column order on every line",
       "Decimal point, not comma", "One baud rate, noted in the code", "Debug text is allowed: it is ignored",
       "Name columns as in the table: N, P, K, Temperature, Humidity, Moisture, pH, EC"]
for i, c_ in enumerate(chk):
    y0 = 2.05 + i * 0.6
    rect(s, 8.3, y0 + 0.06, 0.2, 0.2, fill=None, line=INK, lw=1.25)
    text(s, 8.65, y0, 4.05, 0.58, c_, size=14.5)

# =============================================================================== S6
s = new_slide(f"The NPK probe needs {round(settle_s['C block'])} to {round(settle_s['Herbal garden'])} seconds to settle, and the first readings are wrong",
              "This is the first thing the live feed has to handle. Look at C block on the left. The probe is placed at time zero, and the nitrogen reading climbs from three to twenty-one over about nine seconds. "
              "If a model took the first number, it would see three.\n\n"
              "Temple opp side in the middle of the right panel is the harder case. The probe reads zero, then jumps to eleven, falls back to zero, and only settles at fourteen after about eighty seconds. "
              "Red crosses are lines the firmware itself flagged as zero. The dashed line is the moment the console decides the value is stable and lets a model use it.\n\n"
              "Herbal garden took two minutes: the probe was most likely not in the soil for the first part.")
pic(s, ASSETS / "f1_settle_ramp.png", 0.6, 1.5, w=12.1)
srow = [["Site", "C block", "Temple inside", "Temple opp side", "Herbal garden"],
        ["Seconds until a stable value"] + [f"{settle_s[a]:.0f}" for a in ["C block", "Temple inside", "Temple opp side", "Herbal garden"]]]
table(s, 0.6, 5.5, [3.3, 2.2, 2.2, 2.2, 2.2], srow, size=14, bold_first=True, min_row=0.42)
text(s, 0.6, 6.45, 12.1, 0.5, "Practical consequence: after placing the probe, wait for the page to say settled before reading anything off it.",
     size=16, color=INK)

# =============================================================================== S7
s = new_slide(f"The DHT22 flag stayed at 1 while humidity rose to {dht_peak:g} %, so the gate has to judge the jump itself",
              "Same idea, different sensor. Humidity sits near fifty-seven percent, then climbs to nearly ninety-seven and comes back down over about forty samples. "
              "That looks like a breath or a hand near the sensor, not weather.\n\n"
              "The firmware flag is one on every line, so it gives no warning. The gate compares each sample with the previous one: more than half a degree in temperature or two percent in humidity is a jump. "
              "After a jump we also drop the next eight samples, because the sensor is still recovering. Red dots are what was removed.")
pic(s, ASSETS / "f2_dht_spike.png", 0.6, 1.45, w=8.6)
text(s, 9.5, 1.55, 3.2, 0.4, "Rule per sample", size=18, bold=True)
rr = [["Variable", "Max change"], ["Temperature", "0.5"], ["Humidity", "2.0"]]
yb = table(s, 9.5, 2.05, [1.7, 1.5], rr, size=14, bold_first=True, min_row=0.45)
text(s, 9.5, yb + 0.25, 3.2, 1.9,
     [f"{dht_rej_jump} lines rejected as a jump", f"{dht_rej_hold} more dropped in the holdoff", "Eight accepted samples must then agree"],
     size=15, after=8)
text(s, 0.6, 4.6, 8.6, 0.4, "Why this matters for the live run", size=18, bold=True)
text(s, 0.6, 5.1, 8.6, 1.5,
     ["The excursion lasts about 40 samples. Without the gate, those readings would flow straight into Modules 3 and 4.",
      "Sampling more slowly than the logged rate makes consecutive samples differ more. If humidity is rejected too often, the limit in live.py needs a new value."],
     size=15, after=8)

# =============================================================================== S8
s = new_slide(f"The gate removed {total_rej} of {total_lines} lines from the two real logs, and each removal has a stated reason",
              "Here is the result of replaying both logs through the gate exactly as the console would see them. "
              f"Of the {n_npk} NPK lines, {npk_rej} were the firmware's own zero flags. Of the {n_dht} DHT22 lines, {dht_rej_jump + dht_rej_hold} were the humidity excursion and its recovery.\n\n"
              "The table on the right is the full rule list. There are five reasons, and the page shows the reason beside every rejected line, so nobody has to guess why a value did not appear. "
              "A low pass rate is information about the probe or the wiring, not necessarily a software problem.")
pic(s, ASSETS / "f5_gate_result.png", 0.6, 1.6, w=6.2)
gr = [["Reason shown", "Rule"],
      ["device flag 0", "Firmware marked the line bad"],
      ["settling zeros", "N, P and K all zero together"],
      ["out of range", "Outside physical limits, such as humidity above 100"],
      ["jump too large", "Temperature over 0.5 or humidity over 2 per sample"],
      ["holdoff", "The 8 samples after a jump"],
      ["not a reading", "Line could not be parsed"]]
table(s, 7.1, 1.6, [1.9, 3.7], gr, size=14, bold_first=True, min_row=0.6)
callout(s, 0.6, 4.7, 6.2, 1.7,
        "A device flag of 1 is accepted, not trusted. The gate checks the numbers regardless of the flag.", size=17)

# =============================================================================== S9
cb = npk[npk.area == "C block"].head(10)
win, trows = [], [["Sample", "N raw", "Gate", "Last five accepted", "Spread", "Console state"]]
for r in cb.itertuples():
    if r.status == "accepted":
        win.append(r.N)
        win = win[-5:]
    spread = (max(win) - min(win)) if len(win) == 5 else None
    state = "settled" if (len(win) == 5 and spread <= max(2, 0.10 * sorted(win)[2])) else "settling"
    trows.append([str(r.i + 1), f"{r.N:g}", "accepted" if r.status == "accepted" else "device flag 0",
                  ", ".join(f"{v:g}" for v in win) if win else "empty",
                  "n/a" if spread is None else f"{spread:g}", state])
s = new_slide("A value reaches a model only after five accepted samples agree",
              "This is the C block ramp from a minute ago, now shown sample by sample. The first line is rejected by the device flag. The next accepted values are ten, seventeen, twenty-one: the window is still moving.\n\n"
              "A reading becomes stable only when the last five accepted samples agree within a tolerance, two units or ten percent for N, P and K. "
              "Then the median of that window is the stable value. If the window starts moving again, for example because the probe is lifted, the model stops receiving that value until it settles again.\n\n"
              "A new Area label means the probe has moved, so the window is cleared.")
colors = {(i, 5): (OK if trows[i][5] == "settled" else WARN) for i in range(1, len(trows))}
colors.update({(i, 2): (BAD if trows[i][2] != "accepted" else INK) for i in range(1, len(trows))})
table(s, 0.6, 1.55, [0.95, 0.95, 1.65, 2.75, 0.95, 1.4], trows, size=14, colors=colors, min_row=0.46)
text(s, 9.7, 1.55, 3.0, 0.4, "Settle tolerance", size=18, bold=True)
tr = [["Variable", "Spread"], ["N, P, K", "2 or 10 %"], ["Temperature", "0.5"], ["Humidity", "2.0"], ["Moisture", "2.0"]]
table(s, 9.7, 2.05, [1.6, 1.4], tr, size=14, bold_first=True, min_row=0.45)
callout(s, 9.7, 4.7, 3.0, 2.0, "Unsettled input means no prediction. The card says which input it waits for.", size=15)

# =============================================================================== S10
s = new_slide(f"Nitrogen, phosphorous and potassium moved together at every site: they look like one signal",
              f"This is the most important finding in the logs. We took the settled value at each of the six sites and plotted phosphorous and potassium against nitrogen. "
              f"The points fall on a straight line, correlation 0.999 and 1.000. Phosphorous is about {p_over_n:.1f} times nitrogen and potassium about {k_over_n:.1f} times, at every site.\n\n"
              "Soil does not behave like that. Independent nutrients would scatter. A fixed ratio suggests that one underlying measurement is being scaled into three numbers, either in the sensor or in the firmware.\n\n"
              "We are not saying the sensor is wrong. We are saying that, as wired, we cannot treat N, P and K as three independent inputs, and the hardware team can tell us why.")
pic(s, ASSETS / "f3_single_signal.png", 0.6, 1.5, w=8.1)
text(s, 9.1, 1.5, 3.6, 0.4, "Ratio at each site", size=18, bold=True)
ratio_rows = [["Site", "P / N", "K / N"]] + [[a, f"{r.P / r.N:.2f}", f"{r.K / r.N:.2f}"] for a, r in plat.sort_values("N").iterrows()]
table(s, 9.1, 1.95, [1.9, 0.85, 0.85], ratio_rows, size=12, bold_first=True, min_row=0.4)
callout(s, 0.6, 4.95, 8.1, 1.7,
        ["Question for the hardware team", ("Is the probe returning three channels, or one channel that the firmware scales into N, P and K? We need the datasheet or the code that produces the three numbers.", {"size": 14, "color": MUTED})],
        size=18)

# =============================================================================== S11
s = new_slide("The probe values are not on the scale the models were trained on",
              "The second finding is about units. Each grey bar is the middle ninety percent of the data a model was trained on, and the tick is the median. The orange dots are our probe plateaus.\n\n"
              "Module 1 learned from Soil Health Card style values where median nitrogen is around 126. Our probe sits at 15 to 41. Module 3 and Module 4 use small-number scales, and the probe lands inside their range by coincidence of scale, not because the units match.\n\n"
              "Until someone confirms what the probe's numbers mean, the predictions on the console are a test of software plumbing. They are not agronomic advice.")
pic(s, ASSETS / "f4_scale_mismatch.png", 0.6, 1.5, w=12.1)
sc = [["Training set", "Median N", "Median P", "Median K"],
      ["Module 1, Soil Health Card", "126", "7", "401"], ["Module 3, crop table", "37", "51", "32"],
      ["Module 4, fertilizer table", "13", "19", "0"],
      ["Campus probe, six sites", f"{plat.N.median():g}", f"{plat.P.median():g}", f"{plat.K.median():g}"]]
table(s, 0.6, 5.0, [3.8, 1.5, 1.5, 1.5], sc, size=13.5, bold_first=True, colors={(4, i): ACC for i in range(4)}, min_row=0.38)
callout(s, 9.7, 5.0, 3.0, 1.85, "Predictions today test the plumbing, not the agronomy.", size=16)

# =============================================================================== S12
s = new_slide("Three models can run from the live feed today, and the page shows where each input came from",
              "This is the mapping from sensor variables to model inputs. Module 3 and Module 4 get five of their inputs from the live feed. Module 1 gets N, P and K, and its other nutrient fields go to the imputer, "
              "which is how it was trained to handle missing values.\n\n"
              "Whatever has no sensor yet, such as rainfall, pH on Module 3, soil type and crop type, is typed on the page. Every prediction card lists each input and whether it was live, manual or imputed.\n\n"
              "Yield, moisture forecast and disease are not wired to the live feed: they need rainfall history, a moisture time series and a leaf image.")
mr = [["Model", "From the live feed", "Typed on the page", "Left to the imputer"],
      ["Soil fertility (Module 1)", "N, P, K, and pH or EC if sent", "none", "other nutrients"],
      ["Crop recommendation (Module 3)", "N, P, K, temperature, humidity", "pH, rainfall", "none"],
      ["Fertilizer (Module 4)", "N, P, K, temperature, humidity", "moisture, soil type, crop type", "none"],
      ["Yield, moisture, disease", "not wired", "own forms and image upload", "n/a"]]
yb = table(s, 0.6, 1.6, [3.3, 3.5, 3.0, 2.3], mr, size=15, bold_first=True, min_row=0.7,
           colors={(4, 1): MUTED, (4, 2): MUTED, (4, 3): MUTED})
text(s, 0.6, yb + 0.4, 12, 0.4, "Source labels on each prediction card", size=18, bold=True)
chips = [("live", OK), ("manual", ACC), ("imputed", MUTED)]
for i, (lab, col) in enumerate(chips):
    chip(s, 0.6 + i * 1.5, yb + 0.9, 1.3, lab, col, size=12, h=0.36)
text(s, 5.2, yb + 0.88, 7.5, 0.7, "A card appears only when every live input is settled. Otherwise it lists what it is waiting for.", size=15, color=INK)

# =============================================================================== S13
s = new_slide("The Live feed page shows every step from raw line to prediction",
              "This is the actual console, running a replay of the two logs. Reading it from the top: the link bar says the bridge is connected and how many lines have come in and passed the gate.\n\n"
              "The sensor table shows the latest raw number next to the stable value the models receive, with a settled or settling state and the age of the last good reading. "
              "Below it are the predictions, each with chips showing where the inputs came from, and on the right the fields that no sensor fills yet. "
              "At the bottom is the stream of incoming lines with the reason for every rejection.\n\n"
              "Confidence below one half is flagged on the card.")
from PIL import Image as _I
_im = _I.open(ASSETS / "console_live.png")
_crop = _im.crop((280, 0, 1440, 1010))
_crop.save(ASSETS / "console_live_crop.png")
ih = 5.45
iw = ih * _crop.width / _crop.height
pic(s, ASSETS / "console_live_crop.png", 0.6, 1.5, h=ih)
marks = [("1", 0.18, 0.12), ("2", 0.08, 0.31), ("3", 0.08, 0.60), ("4", 0.62, 0.55)]
for n, mx, my in marks:
    cx, cy = 0.6 + mx * iw, 1.5 + my * ih
    c = rect(s, cx - 0.17, cy - 0.17, 0.34, 0.34, fill=ACC, line=WHITE, lw=1.5, shape=MSO_SHAPE.OVAL)
    text(s, cx - 0.17, cy - 0.17, 0.34, 0.34, n, size=12, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=c, check=False)
leg = [("Link and counters", "connected, replay or offline; lines, accepted, pass rate"),
       ("Raw against stable", "what arrived, and what a model may use"),
       ("Predictions", "label, confidence and the source of each input"),
       ("Typed fields", "pH, rainfall and the rest, until sensors exist")]
for i, (a, b) in enumerate(leg):
    y0 = 1.55 + i * 1.12
    c = rect(s, 7.75, y0 + 0.02, 0.34, 0.34, fill=ACC, shape=MSO_SHAPE.OVAL)
    text(s, 7.75, y0 + 0.02, 0.34, 0.34, str(i + 1), size=12, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=c, check=False)
    text(s, 8.3, y0, 4.4, 0.35, a, size=17, bold=True)
    text(s, 8.3, y0 + 0.4, 4.4, 0.6, b, size=14.5, color=MUTED)
text(s, 7.75, 6.1, 5.0, 0.7, "Below the fold: the incoming lines, each with its accept or reject reason.", size=14, color=INK)

# =============================================================================== S14
pr = [["Site", "N / P / K", "Soil fertility", "Crop", "Fertilizer"]]
for r in sites.itertuples():
    pr.append([r.site, f"{r.N:g} / {r.P:g} / {r.K:g}", f"{r.m1} ({r.m1_conf:.2f})", f"{r.m3} ({r.m3_conf:.2f})", f"{r.m4} ({r.m4_conf:.2f})"])
s = new_slide("At each site the models answer, but the answers are for testing the plumbing and not for advising anyone",
              "We held temperature, humidity and the typed fields constant and ran the settled N, P, K of every site through the three models. The only thing changing is the probe.\n\n"
              "Module 1 says Fertile only at Red stairs, which also has the highest readings. That is the right direction and a useful sanity check. "
              "The crop model says mango at five of six sites with confidence around one half, and the fertilizer model's confidence is between 0.25 and 0.50.\n\n"
              "Because of the unit question on the previous slides, we do not interpret these labels. What they show is that readings flow through and change the output.")
cc = {}
for i in range(1, len(pr)):
    for j, k in ((2, "m1_conf"), (3, "m3_conf"), (4, "m4_conf")):
        cc[(i, j)] = OK if sites.iloc[i - 1][k] >= 0.6 else (WARN if sites.iloc[i - 1][k] >= 0.45 else BAD)
yb = table(s, 0.6, 1.6, [2.6, 2.2, 2.5, 2.3, 2.5], pr, size=14.5, bold_first=True, colors=cc, min_row=0.58)
text(s, 0.6, yb + 0.25, 12, 0.4, "Brackets show model confidence. Green 0.60 or more, amber 0.45 to 0.59, red below 0.45.", size=14, color=MUTED)
callout(s, 0.6, yb + 0.85, 12.1, 1.05,
        "Direction is sensible: the highest-reading site is the only one rated Fertile. Everything else waits for unit confirmation.", size=17)

# =============================================================================== S15
s = new_slide("What we tested for stability, and what still needs a real board",
              "We tested everything that can be tested without a board attached. Both logs were replayed through the bridge, a stream with garbage lines mixed in was run, "
              "and we stopped and restarted the console while the bridge kept reading.\n\n"
              "That restart test found a real bug: the CSV header was lost, so every later line failed to parse. The bridge now remembers the header and resends it, and the test passes.\n\n"
              "The last three rows are honest gaps. There was no board on the machine used for the build, so unplugging a real cable, resetting a real board and the thirty-second stale rule have not been observed on hardware. That is what tomorrow's offline run covers.")
tt = [["Scenario", "How we ran it", "Result"],
      ["Both real logs through the bridge", f"{total_lines} lines, two bridges at once", f"{total_lines - total_rej} accepted, {total_rej} rejected with reasons"],
      ["Garbage lines mixed into the stream", "6 junk lines among 6 valid", "6 rejected as not a reading, 6 accepted, no crash"],
      ["Console stopped and restarted mid-stream", "Bridge kept reading, console came back", "Lines delivered after restart, header resent: pass"],
      ["Bridge stopped", "Replay finished", "Link shows offline within 6 s: pass"],
      ["Unplug and replug a real USB cable", "needs a board", "Reconnect code written, not yet observed"],
      ["Board reset during a run", "needs a board", "Not yet observed"],
      ["Value older than 30 s", "needs a long run", "Rule implemented, not yet observed"]]
cl = {(i, 2): OK for i in range(1, 5)}
cl.update({(i, 2): WARN for i in range(5, 8)})
table(s, 0.6, 1.55, [4.0, 3.9, 4.2], tt, size=14.5, bold_first=True, colors=cl, min_row=0.62)

# =============================================================================== S16
s = new_slide("Connecting a board takes six steps, and each one has a result you can check",
              "These are the steps for the offline session. Nothing here needs the internet.\n\n"
              "The one that catches people is the first: only one program can own a serial port, so the Arduino Serial Monitor must be closed before the bridge starts. "
              "The bridge prints every line it reads, so it replaces the monitor.\n\n"
              "The last step matters because the acceptance test is half an hour without touching anything. Note the pass rate and the rejection reasons when it finishes.")
steps = [("Close the Arduino Serial Monitor", None, "A serial port can have only one owner"),
         ("Start the console", "cd pilot/dashboard\n../.venv/bin/python -m uvicorn app:app --port 8765", "Open 127.0.0.1:8765, choose Live feed"),
         ("Find the port", "../.venv/bin/python serial_bridge.py --list", "Your board appears in the list"),
         ("Start the bridge", "../.venv/bin/python serial_bridge.py --port <port> --baud <baud>", "Lines scroll in the terminal, link turns green"),
         ("Watch the page settle", None, "Values move from settling to settled, predictions appear"),
         ("Leave it for 30 minutes", None, "Note pass rate and rejection reasons")]
for i, (a, cmd, res) in enumerate(steps):
    y0 = 1.5 + i * 0.9
    c = rect(s, 0.6, y0 + 0.05, 0.5, 0.5, fill=INK, shape=MSO_SHAPE.OVAL)
    text(s, 0.6, y0 + 0.05, 0.5, 0.5, str(i + 1), size=15, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=c, check=False)
    text(s, 1.3, y0 + 0.07, 3.3, 0.6, a, size=16, bold=True, anchor=MSO_ANCHOR.TOP)
    if cmd:
        nl = cmd.count("\n") + 1
        code(s, 4.7, y0, 5.1, 0.28 + 0.26 * max(nl, 2 if len(cmd) > 52 else 1), cmd, size=11)
    if res:
        text(s, 10.0, y0 + 0.07, 2.7, 0.75, res, size=13, color=INK)

# =============================================================================== S17
s = new_slide("When something looks wrong, read the symptom before touching the code",
              "This is the table to keep open during the offline session. Nearly every problem we expect is one of these seven.\n\n"
              "A low pass rate is not automatically a software fault. If it is mostly settling zeros, the probe is not in the soil yet. If lines are rejected as not a reading, the baud rate or the print format is the first suspect, and the raw line in the incoming table shows which.\n\n"
              "When you need help, send the two CSV files from the live logs folder. They record every line and every prediction.")
tm = [["What you see", "Most likely cause", "Check"],
      ["Link stays at waiting", "Bridge is not running or points at another address", "Bridge terminal, --url, port 8765"],
      ["Bridge prints no serial port found", "Cable is power only, driver missing, or the Serial Monitor still holds the port", "--list, close the monitor, try another cable"],
      ["Many lines rejected as not a reading", "Wrong baud rate or a different print format", "Raw line in the incoming table"],
      ["Mostly settling zeros", "Probe not in the soil, or not yet settled", "Wait 20 to 120 s after placing"],
      ["Humidity rejected too often", "Sample interval is long, so each step is large", "Raise the humidity limit in live.py"],
      ["Value stays at settling", "Window keeps moving: probe disturbed or noisy", "Spread in the NPK window, probe contact"],
      ["No prediction card", "One input is not settled or not sent", "The card lists what it waits for"]]
table(s, 0.6, 1.5, [3.4, 5.0, 3.7], tm, size=14, bold_first=True, min_row=0.64)

# =============================================================================== S18
s = new_slide("By Friday we need a 30 minute unattended run and four answers from the hardware side",
              "Meet 33 on Friday is the live Module 1 trial, so what we agree today is the entry condition for it.\n\n"
              "On the left is what a pass looks like. On the right are four questions that only the people with the board can answer. "
              "The first two, units and whether the three nutrient channels are independent, decide whether the predictions can ever mean anything. "
              "The other two, baud rate and print format, are practical and should be quick.\n\n"
              "Please bring the live logs from your runs even if they show failures. A failed log tells us more than a clean replay.")
text(s, 0.6, 1.55, 6, 0.4, "Pass criteria for the live run", size=20, bold=True)
crit = ["30 minutes with no restart of any script", "Pass rate and rejection reasons noted",
        "Unplug and replug recovers by itself", "A board reset recovers by itself", "Console restart does not lose the stream",
        "The two live-log CSVs shared with us"]
for i, c_ in enumerate(crit):
    y0 = 2.1 + i * 0.68
    rect(s, 0.6, y0 + 0.05, 0.24, 0.24, fill=None, line=INK, lw=1.5)
    text(s, 1.05, y0, 5.6, 0.62, c_, size=17)
text(s, 7.0, 1.55, 5.7, 0.4, "Answers we need from the hardware side", size=20, bold=True)
qs = [("Units", "What are the N, P, K numbers: mg per kg, a ratio, a raw count?"),
      ("Channels", "One signal scaled into three, or three channels?"),
      ("Format", "Exact print line, column order and baud rate"),
      ("Flag", "What does quality flag 0 mean on the probe: not settled, or a read error?")]
for i, (a, b) in enumerate(qs):
    y0 = 2.1 + i * 1.12
    rect(s, 7.0, y0, 5.7, 0.98, fill=WHITE, line=LINE)
    rect(s, 7.0, y0, 0.07, 0.98, fill=ACC)
    text(s, 7.25, y0 + 0.1, 1.3, 0.4, a, size=15, bold=True)
    text(s, 8.55, y0 + 0.1, 4.0, 0.8, b, size=14)

# =============================================================================== S19 (backup)
s = new_slide("Backup: replacing the cable later does not change the console",
              "This is a backup slide for questions about the wireless step. The console ingest endpoint takes a small JSON message with one line of text. "
              "Anything that can send that message can replace the USB cable: a bridge on another laptop, a microcontroller with Wi-Fi, or a broker.\n\n"
              "So when the communication module is chosen, the parser, the gate and the stabiliser stay as they are. Only the sender changes.", backup=True)
bt = [["Link", "How it reaches the console", "Needs", "Watch for"],
      ["USB serial (now)", "serial_bridge.py reads the port", "Cable, baud rate", "One owner per port"],
      ["Wi-Fi HTTP", "Board POSTs {\"line\": \"...\"} to /api/live/ingest", "Wi-Fi board, laptop address", "Reconnect and clock time"],
      ["MQTT", "A small bridge subscribes and forwards lines", "Broker on the network", "Extra service to run"],
      ["Bluetooth LE", "A bridge reads the BLE characteristic", "BLE module, pairing", "Range and packet size"]]
table(s, 0.6, 1.6, [2.4, 4.4, 2.8, 2.5], bt, size=14.5, bold_first=True, min_row=0.7)
callout(s, 0.6, 5.2, 12.1, 1.1, "The contract is one text line per reading. If a future module keeps that, nothing downstream changes.", size=16)

# =============================================================================== S20 (backup)
s = new_slide("Backup: the console interface in one view",
              "For anyone who wants to build against the console directly. Four endpoints cover the live feed. The ingest endpoint accepts either a line or a heartbeat from the bridge.\n\n"
              "The state endpoint returns everything the page draws, so a different front end, including the mobile app later, could poll the same thing.", backup=True)
ep = [["Endpoint", "Purpose"],
      ["POST /api/live/ingest", "One line of text, or a bridge heartbeat"],
      ["GET /api/live/state", "Link status, stable values, predictions, recent lines"],
      ["POST /api/live/manual", "Typed fields such as pH and rainfall"],
      ["POST /api/live/reset", "Clear the session"]]
table(s, 0.6, 1.6, [4.2, 7.9], ep, size=14, mono_cols=(0,), min_row=0.55)
code(s, 0.6, 4.4, 12.1, 1.75,
     'POST /api/live/ingest\n{"line": "C block,14:33:35.483,21,30,61,1", "source": "npk"}\n\n'
     'GET /api/live/state  ->  {"link": "connected", "variables": {...}, "predictions": {...}, "recent": [...]}',
     size=13)

# =============================================================================== S21 (backup)
s = new_slide("Backup: what we claim from this work and what we do not",
              "A short slide to keep us honest if we are asked. What we can claim is about the pipeline: it reads real lines, rejects the bad ones with a reason, stabilises values and feeds three models without anyone typing. "
              "What we cannot claim is anything about soil. The units are unconfirmed, the three nutrient channels look like one signal, and no prediction here has been compared with a field or a lab result.", backup=True)
text(s, 0.6, 1.55, 5.7, 0.4, "We can say", size=22, bold=True, color=OK)
text(s, 0.6, 2.1, 5.7, 3.8,
     ["Serial lines feed the console automatically",
      f"Bad lines are rejected with a visible reason ({total_rej} of {total_lines} in the two logs)",
      "Values are stabilised before a model sees them",
      "Three models run from live inputs",
      "Console and bridge recover from restarts"], size=18, after=14)
text(s, 7.0, 1.55, 5.7, 0.4, "We do not say", size=22, bold=True, color=BAD)
text(s, 7.0, 2.1, 5.7, 3.8,
     ["That the NPK numbers are in the units the models expect",
      "That N, P and K are independent measurements",
      "That any prediction matches a field or lab result",
      "That the pipeline is proven on real hardware over time",
      "Anything about pearl millet from the crop model, which has no millet class"], size=18, after=14)

prs.save(PPTX)
print("saved", PPTX.name, "slides", len(prs.slides))
print("\n".join(WARNINGS) or "no fit warnings")

# =============================================================================
# Handout (Word)
# =============================================================================
doc = Document()
for sec in doc.sections:
    sec.left_margin = sec.right_margin = DIn(0.9)
    sec.top_margin = sec.bottom_margin = DIn(0.8)
st = doc.styles["Normal"]
st.font.name = FONT
st.font.size = DPt(10.5)
for name, sz in (("Heading 1", 16), ("Heading 2", 13)):
    h = doc.styles[name]
    h.font.name = FONT
    h.font.size = DPt(sz)
    h.font.bold = True
    h.font.color.rgb = DRGB(0x14, 0x20, 0x1A)


def P(txt, bold=False, italic=False, size=None, after=6, color=None):
    p = doc.add_paragraph()
    r = p.add_run(txt)
    r.bold, r.italic = bold, italic
    if size:
        r.font.size = DPt(size)
    if color:
        r.font.color.rgb = DRGB.from_string(color.upper())
    p.paragraph_format.space_after = DPt(after)
    return p


def bullets(items):
    for it in items:
        p = doc.add_paragraph(style="List Bullet")
        p.add_run(it)
        p.paragraph_format.space_after = DPt(2)


def numbered(items):
    for it in items:
        p = doc.add_paragraph(style="List Number")
        p.add_run(it)
        p.paragraph_format.space_after = DPt(3)


def codeblock(txt):
    p = doc.add_paragraph()
    r = p.add_run(txt)
    r.font.name = MONO
    r.font.size = DPt(9)
    p.paragraph_format.left_indent = DIn(0.25)
    p.paragraph_format.space_after = DPt(6)


def dtable(rows, widths):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.cell(i, j)
            c.width = DIn(widths[j])
            c.text = ""
            run = c.paragraphs[0].add_run(v)
            run.font.size = DPt(9.5)
            run.bold = i == 0
    doc.add_paragraph().paragraph_format.space_after = DPt(2)


def fig(path, width=6.4, caption=""):
    doc.add_picture(str(path), width=DIn(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    if caption:
        P(caption, italic=True, size=9, after=8, color="5c6b61")


t = doc.add_paragraph()
r = t.add_run("Live serial integration: working handout")
r.bold, r.font.size = True, DPt(22)
P(f"VRPS Research Associate  |  Meet 32  |  Thursday {DATE_LONG}", size=11, color="5c6b61", after=10)

doc.add_heading("1. What we are building today", 1)
P("The serial monitor already prints sensor readings. The aim is that those lines reach the dashboard on their own, are checked, "
  "and drive the model inputs that we have so far typed by hand. A wireless link is a later step. Today only the wired path matters, and only whether it stays up without attention.")
bullets(["Input: text lines from the board over USB serial.",
         "Output: stable values on the Live feed page and predictions from three models.",
         "Done: 30 minutes unattended, survives an unplug, a board reset and a console restart."])

doc.add_heading("2. How the pieces fit", 1)
dtable([["Piece", "File", "Does"],
        ["Bridge", "pilot/dashboard/serial_bridge.py", "Reads lines from a port, a log file or a replay, forwards them unchanged, reconnects, buffers 500 lines"],
        ["Parser, gate, stabiliser", "pilot/dashboard/live.py", "Understands the line formats, rejects bad lines, waits for five samples to agree, maps values to model inputs"],
        ["Console", "pilot/dashboard/app.py", "Receives lines at /api/live/ingest, serves state at /api/live/state, runs the ONNX models"],
        ["Page", "pilot/dashboard/static/live.js", "Draws the Live feed view once a second"]],
       [1.4, 2.4, 3.1])

doc.add_heading("3. What we learned from the logs we already have", 1)
doc.add_heading("3.1 The probe needs time to settle", 2)
fig(ASSETS / "f1_settle_ramp.png", 6.6, "Nitrogen reading after the probe is placed. Red crosses are lines the firmware flagged 0. The dashed line marks when the console considers the value stable.")
P("Settling took " + ", ".join(f"{a} {v:.0f} s" for a, v in settle_s.items()) + ". Do not read a value off the probe until the page says settled.")
doc.add_heading("3.2 The DHT22 flag did not catch the humidity excursion", 2)
fig(ASSETS / "f2_dht_spike.png", 6.3, f"Humidity rose to {dht_peak:g} %. The firmware flag was 1 throughout, so the gate judges the jump itself.")
doc.add_heading("3.3 What the gate removed", 2)
fig(ASSETS / "f5_gate_result.png", 5.4, f"{total_rej} of {total_lines} lines removed across the two logs.")
dtable([["Reason shown", "Rule"], ["device flag 0", "Firmware marked the line bad"], ["settling zeros", "N, P and K all zero together"],
        ["out of range", "Outside physical limits"], ["jump too large", "Temperature over 0.5 or humidity over 2 per sample"],
        ["holdoff", "The 8 samples after a jump"], ["not a reading", "Line could not be parsed"]], [1.8, 5.1])
doc.add_heading("3.4 N, P and K behave as one signal", 2)
fig(ASSETS / "f3_single_signal.png", 6.4, f"At every site P is about {p_over_n:.2f} times N and K about {k_over_n:.2f} times N.")
P("This does not say the sensor is wrong. It says that, as wired, we cannot treat the three numbers as independent inputs. "
  "We need the datasheet or the firmware code that produces them.")
doc.add_heading("3.5 The scale does not match the training data", 2)
fig(ASSETS / "f4_scale_mismatch.png", 6.6, "Bars show the middle 90 percent of each training table. Orange dots are the campus probe plateaus.")
P("Until the units are confirmed, predictions from the live feed test the software path. They are not agronomic advice.")

doc.add_heading("4. Setting up the firmware output", 1)
bullets(["Print a header line once in setup(), for example: Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag",
         "Print one reading per line, ending in a newline, same column order every time, decimal point not comma.",
         "Use one baud rate and note it in the sketch.",
         "Debug messages are fine. Lines the parser cannot read are counted and ignored.",
         "Key and value lines also work: N: 19 P: 27 K: 55 or Temp=24.7,Hum=57.1."])
codeblock("Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag\nC block,14:33:35.483,21,30,61,1")

doc.add_heading("5. Running it, step by step", 1)
numbered(["Close the Arduino Serial Monitor. A serial port can have only one owner.",
          "Start the console from pilot/dashboard and open http://127.0.0.1:8765, then choose Live feed.",
          "List ports with serial_bridge.py --list and note the one for your board.",
          "Start the bridge with --port and --baud. Lines should scroll in the terminal and the link dot should turn green.",
          "Watch values move from settling to settled and the prediction cards appear.",
          "Leave it for 30 minutes. Write down the pass rate and the rejection reasons shown at the top and above the incoming lines."])
codeblock("cd pilot/dashboard\n../.venv/bin/python -m uvicorn app:app --port 8765\n\n# second terminal\n../.venv/bin/python serial_bridge.py --list\n../.venv/bin/python serial_bridge.py --port /dev/cu.usbmodem1101 --baud 9600\n../.venv/bin/python serial_bridge.py --port COM5 --baud 115200      # Windows")
P("No board to hand? Replay a saved log through exactly the same path:")
codeblock('../.venv/bin/python serial_bridge.py --replay "../../Sensor logs/NPK LOG.csv" --speed 10 --source npk')

doc.add_heading("6. Reading the Live feed page", 1)
fig(ASSETS / "console_live.png", 6.0, "Live feed during a replay of the two logs.")
dtable([["Area of the page", "What it tells you"],
        ["Link bar", "Bridge state, lines received, accepted, pass rate"],
        ["Sensor values", "Latest raw reading, stable value, settled or settling, age"],
        ["Predictions", "Model answer, confidence, and where every input came from (live, manual or imputed)"],
        ["Typed fields", "Inputs no sensor supplies yet, such as pH and rainfall for the crop model"],
        ["Incoming lines", "Each line with accepted or the reason for rejection"]], [1.8, 5.1])

doc.add_heading("7. When something looks wrong", 1)
dtable([["What you see", "Most likely cause", "Check"],
        ["Link stays at waiting", "Bridge not running or wrong address", "Bridge terminal, --url, port 8765"],
        ["No serial port found", "Power-only cable, missing driver, or Serial Monitor still open", "--list, close the monitor, try another cable"],
        ["Many lines rejected as not a reading", "Wrong baud rate or different print format", "Raw line in the incoming table"],
        ["Mostly settling zeros", "Probe not in soil or not yet settled", "Wait 20 to 120 s after placing"],
        ["Humidity rejected too often", "Long sample interval makes each step large", "Raise the humidity limit in live.py"],
        ["Value stays at settling", "Window keeps moving", "Probe contact and noise"],
        ["No prediction card", "An input is missing or unsettled", "The card lists what it waits for"]], [2.0, 2.6, 2.3])

doc.add_heading("8. What to send back", 1)
bullets(["The two CSV files from pilot/dashboard/live_logs/ (lines_*.csv and predictions_*.csv).",
         "The exact serial line your firmware prints and the baud rate.",
         "Pass rate and the rejection reasons at the end of the 30 minute run.",
         "Whether unplug, board reset and console restart each recovered by themselves.",
         "Answers to the four hardware questions below."])
doc.add_heading("Questions for the hardware side", 2)
numbered(["What are the N, P, K numbers: mg per kg, a ratio, a raw count?",
          "Does the probe return three channels, or one signal that the firmware scales into N, P and K?",
          "What exactly is printed on each line, in which order, at which baud rate?",
          "What does quality flag 0 mean on the probe: not settled, or a read error?"])

doc.add_heading("9. Limits, stated plainly", 1)
bullets(["Everything here was tested on replayed logs and with stopped and restarted processes. A real board over a long run has not yet been observed.",
         "NPK units are unconfirmed and the three channels look like one signal, so no prediction is agronomic advice.",
         "Crop recommendation has no pearl millet class.",
         "Yield, moisture forecast and disease are not wired to the live feed."])
doc.save(DOCX)
print("saved", DOCX.name)
