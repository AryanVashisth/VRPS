"""Rough PPTX preview: draws shapes, text, pictures and tables to PNG (layout check only).

    python3 scripts/preview_pptx.py deck.pptx out_dir
"""
from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Emu

SCALE = 96  # px per inch
ARIAL = "/System/Library/Fonts/Supplemental/Arial.ttf"
ARIAL_B = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
COURIER = "/System/Library/Fonts/Courier.ttc"


def font(size_pt, bold=False, mono=False):
    path = COURIER if mono else (ARIAL_B if bold else ARIAL)
    return ImageFont.truetype(path, max(int(size_pt * SCALE / 72), 6))


def px(emu):
    return int(Emu(emu).inches * SCALE)


def color(fill):
    try:
        if fill.type == 1:
            return "#" + str(fill.fore_color.rgb)
    except Exception:  # noqa: BLE001
        pass
    return None


def wrap(draw, txt, f, width):
    out = []
    for para in txt.split("\n"):
        cur = ""
        for w in para.split(" "):
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=f) <= width:
                cur = t
            else:
                out.append(cur)
                cur = w
        out.append(cur)
    return out


def draw_tf(draw, tf, x, y, w, h, default="#14201a"):
    cy = y
    for p in tf.paragraphs:
        runs = p.runs
        if not runs:
            continue
        r = runs[0]
        size = r.font.size.pt if r.font.size else 14
        bold = bool(r.font.bold)
        mono = (r.font.name or "").startswith("Courier")
        f = font(size, bold, mono)
        try:
            col = "#" + str(r.font.color.rgb)
        except Exception:  # noqa: BLE001
            col = default
        txt = "".join(rr.text for rr in runs)
        lines = wrap(draw, txt, f, w)
        lh = size * 1.18 * SCALE / 72
        align = p.alignment
        for ln in lines:
            lw = draw.textlength(ln, font=f)
            xx = x + (w - lw) / 2 if align == 2 else (x + w - lw if align == 3 else x)
            draw.text((xx, cy), ln, font=f, fill=col)
            cy += lh
        after = p.space_after.pt * SCALE / 72 if p.space_after else 0
        cy += after
    return cy


def render(path, out):
    prs = Presentation(path)
    out.mkdir(parents=True, exist_ok=True)
    W, H = px(prs.slide_width), px(prs.slide_height)
    for n, slide in enumerate(prs.slides, 1):
        img = Image.new("RGB", (W, H), "#eef1eb")
        d = ImageDraw.Draw(img)
        try:
            bg = slide.background.fill
            if bg.type == 1:
                d.rectangle([0, 0, W, H], fill="#" + str(bg.fore_color.rgb))
        except Exception:  # noqa: BLE001
            pass
        for sh in slide.shapes:
            x, y, w, h = px(sh.left), px(sh.top), px(sh.width), px(sh.height)
            if sh.shape_type == 13:  # picture
                im = Image.open(BytesIO(sh.image.blob)).convert("RGB").resize((w, h))
                img.paste(im, (x, y))
            elif sh.has_table if hasattr(sh, "has_table") else False:
                tbl = sh.table
                cy = y
                for r in tbl.rows:
                    cx = x
                    rh = px(r.height)
                    need = 0
                    for ci, c in enumerate(r.cells):
                        cw = px(tbl.columns[ci].width)
                        fillc = color(c.fill) or "#ffffff"
                        d.rectangle([cx, cy, cx + cw, cy + rh], fill=fillc, outline="#c5cec3")
                        end = draw_tf(d, c.text_frame, cx + 7, cy + 5, cw - 14, rh)
                        need = max(need, end - cy + 5)
                        if end - cy + 5 > rh + 3:
                            d.rectangle([cx, cy, cx + cw, cy + rh], outline="#ff0000", width=2)
                        cx += cw
                    cy += rh
            else:
                fillc = None
                try:
                    fillc = color(sh.fill)
                except Exception:  # noqa: BLE001
                    pass
                line = None
                try:
                    if sh.line.fill.type == 1:
                        line = "#" + str(sh.line.color.rgb)
                except Exception:  # noqa: BLE001
                    pass
                if sh.shape_type == 1:
                    try:
                        name = str(sh.auto_shape_type)
                    except Exception:  # noqa: BLE001
                        name = ""
                    if "OVAL" in name:
                        d.ellipse([x, y, x + w, y + h], fill=fillc, outline=line)
                    elif "ARROW" in name:
                        d.polygon([(x, y + h * .25), (x + w * .6, y + h * .25), (x + w * .6, y), (x + w, y + h / 2),
                                   (x + w * .6, y + h), (x + w * .6, y + h * .75), (x, y + h * .75)] if "RIGHT" in name
                                  else [(x + w * .25, y), (x + w * .75, y), (x + w * .75, y + h * .6), (x + w, y + h * .6),
                                        (x + w / 2, y + h), (x, y + h * .6), (x + w * .25, y + h * .6)], fill=fillc)
                    elif fillc or line:
                        d.rectangle([x, y, x + w, y + h], fill=fillc, outline=line)
                if sh.has_text_frame and sh.text_frame.text.strip():
                    tf = sh.text_frame
                    anchor = tf.vertical_anchor
                    # measure first for vertical anchor
                    tmp = Image.new("RGB", (10, 10))
                    td = ImageDraw.Draw(tmp)
                    end = draw_tf(td, tf, 0, 0, w, h)
                    off = (h - end) / 2 if anchor == 3 else 0
                    end = draw_tf(d, tf, x, y + off, w, h)
                    if end - (y + off) > h + 6:
                        d.rectangle([x, y, x + w, y + h], outline="#ff0000", width=2)
        # flag anything beyond the slide
        img.save(out / f"slide_{n:02d}.png")
    print("rendered", len(prs.slides))


if __name__ == "__main__":
    render(sys.argv[1], Path(sys.argv[2]))
