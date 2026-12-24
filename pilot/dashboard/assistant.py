"""Farmer assistant: answers spoken/typed questions from the farm's OWN data.

Speech-to-text and text-to-speech happen in the browser (Web Speech API). This module
gets the recognised text, works out what is being asked (`nlu.py`) and builds the
answer from the latest scan, the risk forecast, the treatment plan, the crop stage,
the sensors and the sourced knowledge base. It never answers from general knowledge
and never invents a number: when the data is missing it says what is missing.

There is no language model here. Instead there are three layers, in order:

1. **Topics.** Twenty-odd things it can answer from live data (what is wrong, why, how
   to treat it, without chemicals, spray window, spread, two futures, yield, dose,
   stage, nutrients, soil, water, pests, safety, photos, history, nearby reports, the
   expert, seed, and small talk). `nlu.read` picks one and these handlers build it.
2. **The book.** Anything else is matched against every sentence of
   `crop_health_kb.json`, and the best line is read back with its source.
3. **Asking back.** When two topics are equally likely it asks which one, naming them,
   instead of reciting a menu.

The conversation is remembered: a follow-up ("and how do I stop it?") keeps the subject
of the previous answer. Hindi accepts both Devanagari and romanised (Hinglish) words.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import nlu

INTENTS = ["spray_weather", "cost", "treatment", "spread", "why", "rescan", "yield", "nutrient", "stage", "result"]

LANGS: Dict[str, dict] = {
    "en": {
        "speech": "en-IN",
        "keywords": {
            "spray_weather": ["weather", "spray today", "can i spray", "when to spray", "wind", "rain"],
            "cost": ["cost", "expense", "how much money", "price", "spend"],
            "treatment": ["treat", "cure", "medicine", "spray", "control", "what should i do", "remedy"],
            "spread": ["spread", "risk", "get worse", "increase", "other plants"],
            "why": ["why", "cause", "reason", "how did"],
            "rescan": ["again", "rescan", "scan next", "next scan", "check again"],
            "yield": ["yield", "loss", "production", "harvest"],
            "nutrient": ["nutrient", "fertilizer", "deficiency", "yellow", "npk"],
            "stage": ["stage", "calendar", "days after sowing", "growth"],
            "result": ["which disease", "what disease", "result", "diagnosis", "what is wrong"],
        },
    },
    "hi": {
        "speech": "hi-IN",
        "keywords": {
            "spray_weather": ["मौसम", "mausam", "aaj spray", "आज छिड़काव", "हवा", "hawa", "barish", "बारिश", "kab spray",
                              "कब छिड़काव", "chhidkav kab"],
            "cost": ["खर्च", "kharcha", "kharch", "लागत", "lagat", "kitna paisa", "कितना पैसा", "कीमत", "keemat"],
            "treatment": ["इलाज", "ilaaj", "ilaj", "दवा", "dawa", "dava", "उपचार", "upchar", "छिड़काव", "chhidkav",
                          "spray", "kya karu", "क्या करूँ", "क्या करें", "kya kare"],
            "spread": ["फैल", "fail", "phail", "faile", "खतरा", "khatra", "badhegi", "बढ़", "jokhim", "जोखिम"],
            "why": ["क्यों", "kyun", "kyu", "kyon", "कारण", "karan", "wajah", "वजह"],
            "rescan": ["दोबारा", "dobara", "फिर से", "phir se", "kab scan", "अगला स्कैन"],
            "yield": ["उपज", "upaj", "पैदावार", "paidawar", "nuksan", "नुकसान", "फसल कितनी"],
            "nutrient": ["पोषक", "poshak", "खाद", "khad", "urvarak", "उर्वरक", "कमी", "kami", "पीला", "peela", "peeli"],
            "stage": ["अवस्था", "avastha", "stage", "कितने दिन", "kitne din", "कैलेंडर"],
            "result": ["कौन सी बीमारी", "kaun si bimari", "konsi bimari", "क्या बीमारी", "kya bimari", "नतीजा", "result"],
        },
    },
}

DISEASE_HI = {"Healthy": "स्वस्थ", "Rust": "रतुआ (रस्ट)", "Blast": "ब्लास्ट", "Downy mildew": "मृदुरोमिल आसिता (डाउनी मिल्ड्यू)"}
LEVEL_HI = {"low": "कम", "moderate": "मध्यम", "high": "अधिक"}
STATUS_HI = {"suitable": "उपयुक्त", "caution": "सावधानी", "not_recommended": "उचित नहीं"}


def detect_intent(text: str, lang: str) -> Optional[str]:
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    packs = [LANGS.get(lang, LANGS["en"])] + [p for k, p in LANGS.items() if k != lang]
    # intent order decides first (specific before general: "spray today" before "spray"),
    # then the chosen language before the others (farmers mix Hindi and English words)
    for intent in INTENTS:
        for pack in packs:
            if any(k in t for k in pack["keywords"][intent]):
                return intent
    return None


def _dname(d: Optional[str], lang: str) -> str:
    return DISEASE_HI.get(d or "", d or "") if lang == "hi" else (d or "")


TOPIC_NAMES = {
    "result": ("what the photo shows", "फ़ोटो में क्या मिला"), "why": ("why it happens", "यह क्यों होता है"),
    "treatment": ("the treatment", "इलाज"), "organic": ("control without chemicals", "बिना रसायन रोकथाम"),
    "spray_weather": ("whether to spray today", "आज छिड़काव करें या नहीं"), "weather": ("the weather", "मौसम"),
    "spread": ("how far it can spread", "कितना फैल सकता है"), "future": ("what happens if you do nothing", "कुछ न करने पर क्या होगा"),
    "yield": ("the yield loss", "उपज का नुकसान"), "cost": ("the cost", "खर्च"), "dose": ("how much to use", "कितनी मात्रा"),
    "stage": ("the crop stage", "फसल की अवस्था"), "nutrient": ("a nutrient deficiency", "पोषक तत्व की कमी"),
    "soil": ("the soil reading", "मिट्टी की रीडिंग"), "water": ("soil moisture and watering", "नमी और सिंचाई"),
    "pest": ("insect pests", "कीट"), "safety": ("spraying safely", "छिड़काव में सुरक्षा"),
    "scan": ("taking the photo", "फ़ोटो कैसे लें"), "rescan": ("when to scan again", "दोबारा कब स्कैन करें"),
    "history": ("this field's history", "इस खेत का इतिहास"), "alert": ("reports near you", "आसपास की सूचनाएँ"),
    "expert": ("reaching an expert", "विशेषज्ञ से संपर्क"), "seed": ("seed and sowing", "बीज और बुवाई"),
}

_BOOK = None


def book():
    """The knowledge base as searchable sentences (built once)."""
    global _BOOK
    if _BOOK is None:
        import crop_health as ch
        _BOOK = nlu.build_book(ch.kb())
    return _BOOK


def answer(question: str, lang: str, ctx: dict, state: Optional[dict] = None) -> dict:
    """Answer one question. `state` is what the previous answer returned, for follow-ups."""
    lang = lang if lang in LANGS else "en"
    read = nlu.read(question or "", state)
    fn: Dict[str, Callable] = {
        "about": _about, "why": _why, "treatment": _treatment, "spread": _spread, "cost": _cost, "rescan": _rescan,
        "spray_weather": _spray, "yield": _yield, "nutrient": _nutrient, "stage": _stage, "result": _result,
        "organic": _organic, "weather": _weather, "future": _future, "dose": _dose, "soil": _soil, "water": _water,
        "pest": _pest, "safety": _safety, "scan": _scan_how, "history": _history, "alert": _alert,
        "expert": _expert, "seed": _seed, "capability": _capability, "greeting": _greeting, "identity": _identity,
    }
    topic = read["topic"]
    subject = read["subject"]

    hits = book().search(question or "", limit=2)
    # Both layers are scored on their own scale, so compare how far each clears its own bar.
    BOOK_BAR = 6.5
    topic_strength = read["score"] / nlu.CLEAR
    book_strength = (hits[0][0] / BOOK_BAR) if hits else 0.0

    # 1. a topic we answer from live data, unless the book has a clearly better sentence
    if topic in fn and read["score"] >= nlu.CLEAR and topic_strength >= book_strength:
        text, used = fn[topic](lang, ctx, subject) if _takes_subject(fn[topic]) else fn[topic](lang, ctx)
        return _out(text, used, lang, topic, subject, read)

    # 2. the book: the closest sourced sentence
    if hits and hits[0][0] >= 4.0:
        text, used = _from_book(lang, hits)
        return _out(text, used, lang, (hits[0][1].get("topic") or topic), subject, read)

    # 3. a topic that was likely but not certain, still better than nothing
    if topic in fn:
        text, used = fn[topic](lang, ctx, subject) if _takes_subject(fn[topic]) else fn[topic](lang, ctx)
        return _out(text, used, lang, topic, subject, read)

    # 4. ask back, naming the two closest things
    return _out(_ask_back(lang, read), [], lang, None, subject, read)


def _takes_subject(f: Callable) -> bool:
    return getattr(f, "_subject", False)


def with_subject(f: Callable) -> Callable:
    f._subject = True
    return f


def _out(text: str, used: List[str], lang: str, topic, subject, read: dict) -> dict:
    return {"intent": topic, "text": text, "speech_lang": LANGS[lang]["speech"], "used": used,
            "understood": {"topic": topic, "subject": list(subject) if subject else None,
                           "score": read["score"], "confident": read["confident"]},
            "state": {"topic": topic, "subject": list(subject) if subject else None}}


def _from_book(lang: str, hits) -> Tuple[str, List[str]]:
    import crop_health as ch
    best = hits[0][1]
    text = best.get("text_hi") if lang == "hi" and best.get("text_hi") else best["text_en"]
    srcs = ch.kb().get("sources", {})
    name = (srcs.get(best.get("source")) or {}).get("name") or best.get("source")
    if name and best.get("source") != "project":
        text += (f" (स्रोत: {name})" if lang == "hi" else f" (source: {name})")
    elif best.get("source") == "project":
        text += (" (यह इस ऐप की सेटिंग है, प्रकाशित आँकड़ा नहीं।)" if lang == "hi"
                 else " (this is the app's own setting, not a published figure.)")
    return text, ["knowledge base"]


def _ask_back(lang: str, read: dict) -> str:
    names = [TOPIC_NAMES[k][1 if lang == "hi" else 0] for k in (read.get("topic"), read.get("second"))
             if k in TOPIC_NAMES]
    if len(names) >= 2:
        return (f"समझ नहीं आया। आप {names[0]} पूछ रहे हैं या {names[1]}?" if lang == "hi"
                else f"I am not sure. Do you mean {names[0]}, or {names[1]}?")
    if names:
        return (f"क्या आप {names[0]} के बारे में पूछ रहे हैं? सवाल थोड़ा और साफ़ लिखें या बोलें।" if lang == "hi"
                else f"Do you mean {names[0]}? Say it a little differently and I will try again.")
    return (_help_hi() if lang == "hi" else _help_en())


def _help_en() -> str:
    return ("I can answer from your latest scan and farm data: which disease, why it happens, the treatment, "
            "whether it can spread, the cost, when to scan again, whether to spray today, the crop stage, "
            "nutrient deficiency and yield loss.")


def _help_hi() -> str:
    return ("मैं आपके आख़िरी स्कैन और खेत के आँकड़ों से जवाब दे सकता हूँ: कौन सी बीमारी, क्यों हुई, इलाज, फैलने का खतरा, "
            "खर्च, दोबारा कब स्कैन करें, आज छिड़काव करें या नहीं, फसल की अवस्था, पोषक तत्व की कमी और उपज का नुकसान।")


def _no_scan(lang: str):
    return (("अभी कोई स्कैन नहीं है। पहले पत्ती की साफ़ फ़ोटो लेकर स्कैन करें।" if lang == "hi"
             else "There is no scan yet. Take a clear photo of the leaf and scan it first."), [])


def _scan(ctx) -> Optional[dict]:
    s = ctx.get("scan")
    return s if s and s.get("result") else None


def _result(lang, ctx):
    s = _scan(ctx)
    if not s:
        return _no_scan(lang)
    r = s["result"]
    st = r.get("status")
    if st != "ok":
        msg = r.get("message") or ""
        return ((f"आख़िरी फ़ोटो से पक्का नतीजा नहीं मिला। {'फ़ोटो दोबारा लें या विशेषज्ञ से पूछें।'}" if lang == "hi"
                 else f"The last photo did not give a confirmed answer. {msg}"), ["scan"])
    conf = round(100 * (r.get("confidence") or 0))
    sev = (r.get("severity") or {}).get("level")
    if lang == "hi":
        t = f"आख़िरी स्कैन: {_dname(r['disease'], 'hi')}, विश्वास {conf} प्रतिशत।"
        if sev and sev not in ("unknown", "none"):
            t += f" फ़ोटो में लक्षण का स्तर: {sev}।"
        t += " यह मॉडल का अनुमान है, पक्की जाँच नहीं।"
    else:
        t = f"Latest scan: {r['disease']}, {conf}% confidence."
        if sev and sev not in ("unknown", "none"):
            t += f" Image severity estimate: {sev}."
        t += " This is the model's reading, not a laboratory confirmation."
    return t, ["scan"]


def _why(lang, ctx):
    s = _scan(ctx)
    if not s or s["result"].get("status") != "ok":
        return _no_scan(lang) if not s else _result(lang, ctx)
    r = s["result"]
    adv = r.get("advice") or {}
    if r["disease"] == "Healthy":
        return (("इस पत्ती पर रोग नहीं मिला।" if lang == "hi" else "No disease was found on this leaf."), ["scan"])
    if lang == "hi":
        t = f"{_dname(r['disease'], 'hi')}: {adv.get('what_hi', '')}"
        if adv.get("favours_hi"):
            t += f" अनुकूल मौसम: {adv['favours_hi']}"
    else:
        t = f"{r['disease']}: {adv.get('what_en', '')}"
        if adv.get("favours_en"):
            t += f" Weather that favours it: {adv['favours_en']}"
    wx = (ctx.get("forecast") or {})
    if wx.get("available"):
        t += (f" अगले दिनों का खतरा: {LEVEL_HI.get(wx['level'], wx['level'])}।" if lang == "hi"
              else f" Risk over the next days: {wx['level']}.")
    return t, ["scan", "advice"] + (["weather"] if wx.get("available") else [])


def _treatment(lang, ctx):
    s = _scan(ctx)
    if not s:
        return _no_scan(lang)
    r = s["result"]
    if r.get("status") != "ok":
        return _result(lang, ctx)
    adv = r.get("advice") or {}
    lines = adv.get("do_hi" if lang == "hi" else "do_en") or []
    if not lines:
        return (("इस नतीजे के लिए सत्यापित इलाज की जानकारी नहीं है। अपने KVK से पूछें।" if lang == "hi"
                 else "No verified treatment information for this result. Please ask your KVK."), ["scan"])
    tail = adv.get("disclaimer_hi" if lang == "hi" else "disclaimer_en") or ""
    return " ".join(lines[:3]) + " " + tail, ["scan", "advice (TNAU / ICRISAT)"]


def _spread(lang, ctx):
    f = ctx.get("forecast") or {}
    if not f.get("available"):
        reason = f.get("reason_en") or "No forecast."
        return (("फैलने का खतरा अभी नहीं बताया जा सकता: स्कैन में रोग की पुष्टि या मौसम का पूर्वानुमान नहीं है।" if lang == "hi"
                 else f"The spread risk cannot be given right now. {reason}"), [])
    fav = sum(1 for d in f["timeline"] if d["favourable"])
    if lang == "hi":
        t = (f"{_dname(f['disease'], 'hi')} के फैलने का संकेतक खतरा: {LEVEL_HI.get(f['level'], f['level'])}। "
             f"अगले {len(f['timeline'])} में से {fav} दिन मौसम इस रोग के अनुकूल है। यह अनुमान है, पक्का पूर्वानुमान नहीं।")
    else:
        t = (f"Indicative risk of {f['disease'].lower()} spreading: {f['level']}. {fav} of the next "
             f"{len(f['timeline'])} days have weather that suits it. This is an indicative assessment, not a validated forecast.")
    return t, ["forecast", "weather", "scan"]


def _cost(lang, ctx):
    c = ctx.get("cost")
    if not c:
        # the cost calculator is switched off in the page for now; the dose is still useful
        return (("खर्च का हिसाब अभी ऐप में बंद है। 'फैलाव और रोकथाम' में दवा की मात्रा प्रति एकड़ दी गई है; भाव अपनी दुकान से पूछें।"
                 if lang == "hi" else
                 "The cost calculator is switched off in the page at the moment. Spread & control shows how much "
                 "product you need per acre; ask your shop for the price."), [])
    q = c["quantity_kg"]
    if lang == "hi":
        t = f"{c['acres']} एकड़ के लिए {c['product']} लगभग {q} किलो ({c['sprays']} छिड़काव)।"
        t += f" कुल अनुमानित खर्च {c['total']} रुपये।" if c.get("total") is not None else " भाव भरने पर खर्च दिखेगा।"
    else:
        t = f"For {c['acres']} acres you need about {q} kg of {c['product']} ({c['sprays']} spray(s))."
        t += f" Estimated total: Rs {c['total']}." if c.get("total") is not None else " Enter the prices to see the cost."
    return t, ["cost calculator (your prices)"]


def _rescan(lang, ctx):
    f = ctx.get("forecast") or {}
    lvl = f.get("level") if f.get("available") else None
    days = "3-4" if lvl in ("moderate", "high") else "7"
    if lang == "hi":
        t = f"लगभग {days} दिन बाद उसी जगह की पत्तियों को दोबारा स्कैन करें, बारिश के बाद पहले भी।"
    else:
        t = f"Scan the same plants again in about {days} days, or sooner after rain."
    if lvl:
        t += (f" (खतरा: {LEVEL_HI.get(lvl, lvl)})" if lang == "hi" else f" (current risk: {lvl})")
    return t, ["forecast"] if lvl else []


def _spray(lang, ctx):
    sp = ctx.get("spray") or {}
    if not sp.get("available"):
        return (("मौसम का पूर्वानुमान नहीं मिला, इसलिए छिड़काव की सलाह नहीं दी जा सकती।" if lang == "hi"
                 else "No weather forecast, so no spraying advice can be given."), [])
    now = sp["now"]
    w = sp.get("next_window")
    if lang == "hi":
        t = f"अभी छिड़काव: {STATUS_HI[now['status']]}।"
        if now["reasons"]:
            t += " कारण: " + ", ".join(now["reasons"]) + "।"
        if w:
            t += f" अगला ठीक समय: {w['from'][5:16].replace('T', ' ')} से।"
        t += " दवा के लेबल के निर्देश सबसे ऊपर हैं।"
    else:
        t = f"Spraying now: {now['status'].replace('_', ' ')}."
        if now["reasons"]:
            t += " Because: " + ", ".join(now["reasons"]) + "."
        if w:
            t += f" Next suitable window from {w['from'][5:16].replace('T', ' ')}."
        t += " The product label always comes first."
    return t, ["weather forecast"]


def _yield(lang, ctx):
    y = ctx.get("yield")
    s = _scan(ctx)
    if not s or s["result"].get("status") != "ok":
        return _no_scan(lang)
    d = s["result"]["disease"]
    if y and y.get("available"):
        lo, hi = y["loss_range_pct"]
        return ((f"गिने गए पौधों के आधार पर उपज में लगभग {lo}-{hi} प्रतिशत नुकसान (ICRISAT तरीका)।" if lang == "hi"
                 else f"From the plants you counted, about {lo}-{hi}% yield loss (ICRISAT method)."), ["yield (your counts)"])
    if d == "Healthy":
        return (("रोग नहीं मिला, इसलिए नुकसान का अनुमान नहीं है।" if lang == "hi" else "No disease found, so no loss estimate."), ["scan"])
    if d == "Downy mildew":
        return (("नुकसान जानने के लिए 'उपज पर असर' में कम से कम 10 पौधों को 1-5 अंक दें।" if lang == "hi"
                 else "To estimate the loss, score at least 10 plants 1-5 under Yield impact."), ["scan"])
    return ((f"{_dname(d, 'hi')} के लिए स्रोतों में नुकसान का कोई पक्का आँकड़ा नहीं है, इसलिए संख्या नहीं दी जा रही।" if lang == "hi"
             else f"The sources give no validated loss figure for {d.lower()}, so no number is given."), ["scan"])


@with_subject
def _nutrient(lang, ctx, subject=None):
    if subject and subject[0] == "nutrient":
        return _about(lang, ctx, subject)
    diff = ctx.get("differential")
    soil = ctx.get("soil") or {}
    parts: List[str] = []
    used = []
    if soil.get("fertility"):
        parts.append(f"मिट्टी की उर्वरता (NPK सेंसर): {soil['fertility']}।" if lang == "hi"
                     else f"Soil fertility from the NPK reading: {soil['fertility']}.")
        used.append("soil NPK")
    else:
        parts.append("NPK रीडिंग नहीं मिली।" if lang == "hi" else "No NPK reading is available.")
    if diff:
        parts.append((f"सबसे संभावित कारण: {diff['category_hi']}।" if lang == "hi" else f"Most likely cause: {diff['category_en']}."))
        used.append("disease vs deficiency check")
    else:
        parts.append("'रोग या कमी?' में लक्षण चुनें ताकि तुलना हो सके।" if lang == "hi"
                     else "Tick the symptoms under 'Disease or deficiency?' for a comparison.")
    return " ".join(parts), used


def _stage(lang, ctx):
    g = ctx.get("stage") or {}
    st = g.get("stage")
    if not st:
        return (("बुवाई की तारीख़ 'फसल कैलेंडर' में भरें।" if lang == "hi" else "Enter the sowing date in the Crop calendar."), [])
    das = g.get("days_after_sowing")
    if lang == "hi":
        t = f"बुवाई के {das} दिन: {st['name_hi']} (अनुमानित)। ध्यान दें: {', '.join(_dname(d, 'hi') for d in st['diseases'])}।"
    else:
        t = f"Day {das} after sowing: {st['name_en']} (approximate). Watch for: {', '.join(st['diseases'])}."
    return t, ["crop profile"]


# ------------------------------------------------------------------ new topics
def _hi(lang: str) -> bool:
    return lang == "hi"


def _kb():
    import crop_health as ch
    return ch.kb()


@with_subject
def _organic(lang, ctx, subject=None):
    """What TNAU/ICRISAT say to do without a chemical, for this disease."""
    disease = _subject_disease(ctx, subject)
    plan = ctx.get("treatment") or {}
    lines = list(plan.get("non_chemical") or [])
    if not lines and disease:
        lines = list((_kb().get("treatments", {}).get("non_chemical") or {}).get(disease) or [])
    if not lines:
        return (("बिना रसायन के उपाय इस नतीजे के लिए स्रोतों में नहीं हैं।" if _hi(lang)
                 else "The sources list no non-chemical step for this result."), [])
    head = ("बिना रसायन, स्रोतों के अनुसार: " if _hi(lang) else "Without chemicals, from the sources: ")
    bio = plan.get("biological_en") or _kb().get("treatments", {}).get("biological_en")
    return head + " ".join(lines[:2]) + (f" {bio}" if bio else ""), ["advice (TNAU / ICRISAT)"]


def _subject_disease(ctx, subject):
    if subject and subject[0] == "disease":
        return subject[1]
    r = (_scan(ctx) or {}).get("result") or {}
    return r.get("disease") if r.get("status") == "ok" else None


def _weather(lang, ctx):
    f = ctx.get("spray") or {}
    risk = ctx.get("forecast") or {}
    w = ctx.get("weather_ok") or {}
    if not f.get("available") and not w.get("ok"):
        return (("मौसम का पूर्वानुमान अभी नहीं मिल रहा: " + (w.get("reason") or "कारण पता नहीं") if _hi(lang)
                 else "The weather forecast is not available right now. " + (w.get("reason") or "")), [])
    parts = []
    if risk.get("available"):
        fav = sum(1 for d in risk["timeline"] if d["favourable"])
        parts.append((f"अगले {len(risk['timeline'])} में से {fav} दिन {_dname(risk['disease'], 'hi')} के अनुकूल हैं।"
                      if _hi(lang) else
                      f"{fav} of the next {len(risk['timeline'])} days suit {risk['disease'].lower()}."))
    if f.get("available"):
        parts.append((f"अभी छिड़काव: {STATUS_HI[f['now']['status']]}।" if _hi(lang)
                      else f"For spraying right now: {f['now']['status'].replace('_', ' ')}."))
    if w.get("stale"):
        parts.append(("यह पुराना पूर्वानुमान है (नया नहीं मिला)।" if _hi(lang)
                      else "This is a stored forecast; a fresh one could not be fetched."))
    return " ".join(parts), ["weather forecast"]


def _future(lang, ctx):
    sc = ctx.get("scenarios") or {}
    s = _scan(ctx)
    if not sc or not s:
        return _no_scan(lang)
    no = (sc.get("no_action") or {}).get("symptoms_en")
    yes = (sc.get("with_care") or sc.get("treated") or {}).get("symptoms_en")
    if not no:
        return _spread(lang, ctx)
    t = (("कुछ न करने पर: " + no) if _hi(lang) else ("If nothing is done: " + no))
    if yes:
        t += (" देखभाल करने पर: " + yes) if _hi(lang) else (" If treated as advised: " + yes)
    t += (" 'फसल स्वास्थ्य समय-रेखा' में दोनों हालत की तस्वीर भी बनी है।" if _hi(lang)
          else " Health timeline draws both futures from your own photo.")
    return t, ["scan", "advice (TNAU / ICRISAT)"]


@with_subject
def _dose(lang, ctx, subject=None):
    """How much of what. Only products and doses that are in the knowledge base."""
    if subject and subject[0] == "nutrient":
        n = (_kb().get("nutrients") or {}).get(subject[1]) or {}
        fix = n.get("fix_hi") if _hi(lang) and n.get("fix_hi") else n.get("fix_en")
        if fix:
            return fix, ["knowledge base"]
    disease = _subject_disease(ctx, subject)
    plan = ctx.get("treatment") or {}
    picks = list(plan.get("chemical") or [])
    if not picks:
        prods = (_kb().get("treatments", {}).get("products") or {}).values()
        picks = [p for p in prods if not disease or disease in (p.get("diseases") or [])][:2]
    if not picks:
        return (("इस नतीजे के लिए स्रोतों में मात्रा नहीं दी गई है। अपने KVK से पूछें।" if _hi(lang)
                 else "The sources give no dose for this one. Ask your KVK."), [])
    acres = ((ctx.get("profile") or {}).get("acres"))
    out = []
    for p in picks[:2]:
        per_ha, unit = p.get("dose_per_ha"), p.get("unit") or "g"
        line = f"{p.get('name')}: {per_ha} {unit}/ha"
        if acres:
            line += f" (~{round(per_ha * float(acres) / 2.471, 1)} {unit} for your {acres} acres)"
        if p.get("repeat"):
            line += f", {p['repeat']}"
        out.append(line)
    water = _kb().get("treatments", {}).get("water_volume_en")
    tail = (" मात्रा पैकेट के लेबल से मिलाएँ; लेबल सबसे ऊपर है।" if _hi(lang)
            else " Check it against the label on the pack you buy; the label comes first.")
    return "TNAU: " + "; ".join(out) + "." + (f" {water}" if water else "") + tail, ["advice (TNAU / ICRISAT)"]


def _soil(lang, ctx):
    soil = ctx.get("soil") or {}
    if not soil or soil.get("available") is False:
        return (("मिट्टी की NPK रीडिंग नहीं मिल रही। सेंसर जुड़ा है या नहीं, 'मिट्टी' मॉड्यूल में देखें।" if _hi(lang)
                 else "No soil NPK reading is coming through. Check the sensor in the soil module."), [])
    n, p, k = soil.get("n"), soil.get("p"), soil.get("k")
    t = (f"मिट्टी की ताज़ा रीडिंग: N {n}, P {p}, K {k}" if _hi(lang) else f"Latest soil reading: N {n}, P {p}, K {k}")
    if soil.get("fertility"):
        t += (f", उर्वरता {soil['fertility']}।" if _hi(lang) else f", fertility {soil['fertility']}.")
    t += (" यह मॉड्यूल 1 का सेंसर है, मिट्टी जाँच रिपोर्ट नहीं।" if _hi(lang)
          else " That is the Module 1 sensor, not a laboratory soil test.")
    return t, ["soil NPK (Module 1)"]


def _water(lang, ctx):
    m = ctx.get("moisture") or {}
    if not m or m.get("available") is False:
        return (("नमी की रीडिंग नहीं मिल रही, इसलिए सिंचाई की सलाह नहीं दी जा सकती।" if _hi(lang)
                 else "No soil moisture reading is coming through, so no watering advice can be given."), [])
    lvl, val = m.get("level"), m.get("value_pct")
    t = (f"मिट्टी की नमी {val} प्रतिशत ({lvl})।" if _hi(lang) else f"Soil moisture is {val}% ({lvl}).")
    if lvl == "dry":
        t += (" यह सूखी तरफ़ है; सिंचाई पर विचार करें।" if _hi(lang) else " That is on the dry side; consider irrigating.")
    elif lvl == "wet":
        t += (" लगातार गीली पत्तियाँ रोग बढ़ाती हैं; अभी और पानी न दें।" if _hi(lang)
              else " Leaves that stay wet help disease; hold off more water for now.")
    t += (" सीमाएँ मिट्टी के प्रकार से हैं (मॉड्यूल 2)।" if _hi(lang)
          else " The limits come from your soil type (Module 2).")
    return t, ["soil moisture (Module 2)"]


def _pest(lang, ctx):
    g = ctx.get("stage") or {}
    st = g.get("stage")
    pests = _kb().get("pests", {})
    sid = st.get("id") if isinstance(st, dict) else st
    here = [p for p in pests.values() if not sid or sid in (p.get("stages") or [sid])]
    if not here:
        here = list(pests.values())
    p = here[0]
    t = (f"इस समय देखने लायक कीट: {p.get('name_hi') or p.get('name_en')}. {p.get('symptom_en')}" if _hi(lang)
         else f"The pest to look for around now is {p.get('name_en')}. {p.get('symptom_en')}")
    t += (" बिना रसायन: " if _hi(lang) else " Without chemicals: ") + (p.get("cultural_en") or "")
    t += (" मॉडल कीट नहीं पहचानता, यह कैलेंडर से है।" if _hi(lang)
          else " The photo model does not identify insects; this comes from the crop calendar.")
    return t, ["crop calendar", "knowledge base"]


def _safety(lang, ctx):
    tr = _kb().get("treatments", {})
    ppe = tr.get("ppe_en")
    if isinstance(ppe, (list, tuple)):
        ppe = " ".join(ppe[:3])
    t = (ppe or "") + (" दवा का लेबल सबसे ऊपर है: मात्रा, सुरक्षा और कटाई से पहले का अंतराल वहीं देखें।" if _hi(lang)
                       else " The label on the pack comes first: dose, safety and the waiting period before harvest are on it.")
    t += (" यह ऐप कटाई से पहले का अंतराल नहीं बताता, क्योंकि स्रोतों में नहीं है।" if _hi(lang)
          else " This app does not give a pre-harvest interval, because the sources do not state one.")
    return t, ["advice (TNAU / ICRISAT)"]


def _scan_how(lang, ctx):
    t = ("एक पत्ती को फ़ोटो में भर दें, दिन के उजाले में, छाया या चमक के बिना, और फ़ोन स्थिर रखें। "
         "फ़ोटो ठीक न हो तो ऐप पहले यही बताता है, नतीजा नहीं देता।" if _hi(lang) else
         "Fill the frame with one leaf, in daylight, no glare and no deep shadow, and hold the phone still. "
         "If the photo is not usable the app says so first instead of giving a disease name.")
    s = _scan(ctx)
    if s:
        t += (" आख़िरी स्कैन इसी तरह लिया गया था।" if _hi(lang) else "")
    return t, []


def _history(lang, ctx):
    tl = ctx.get("timeline") or {}
    series = tl.get("series") or []
    tr = (tl.get("trend") or {})
    if not series:
        return (("इस खेत का अभी कोई स्कैन इतिहास नहीं है।" if _hi(lang) else "There is no scan history for this field yet."), [])
    last = series[-1]
    t = (f"{len(series)} स्कैन दर्ज हैं; ताज़ा स्वास्थ्य अंक {last.get('score')}।" if _hi(lang)
         else f"{len(series)} scans are stored; the latest health score is {last.get('score')}.")
    if tr.get("trend"):
        word = {"improving": ("सुधार", "improving"), "worsening": ("बिगड़ाव", "worsening"),
                "stable": ("स्थिर", "stable")}.get(tr["trend"], (tr["trend"], tr["trend"]))
        t += (f" रुझान: {word[0]}।" if _hi(lang) else f" Trend: {word[1]}.")
    elif tr.get("reason_en"):
        t += " " + tr["reason_en"]
    return t, ["scan history"]


def _alert(lang, ctx):
    a = ctx.get("alerts")
    if not a:
        return (("आसपास की सूचनाओं के लिए पहले खेत का स्थान तय करें।" if _hi(lang)
                 else "Set the farm location first to see reports near you."), [])
    cl = a.get("clusters") or []
    if not cl:
        return (("आपके आसपास किसी रोग का समूह दर्ज नहीं है। अकेली सूचनाएँ प्रकोप नहीं मानी जातीं।" if _hi(lang)
                 else "No cluster of reports near you. Single reports are never called an outbreak."), ["nearby reports"])
    c = cl[0]
    t = (f"पास में {c.get('count')} सूचनाएँ: {_dname(c.get('disease'), 'hi')}।" if _hi(lang)
         else f"{c.get('count')} reports nearby: {c.get('disease')}.")
    t += (" ये किसानों की बिना जाँची सूचनाएँ हैं।" if _hi(lang) else " These are farmers' unverified reports.")
    return t, ["nearby reports"]


def _expert(lang, ctx):
    t = ("'विशेषज्ञ सहायता' में सवाल और फ़ोटो भेज सकते हैं। किसान कॉल सेंटर: 1800-180-1551 (निःशुल्क)।" if _hi(lang)
         else "Use Expert help to send your question with the photo. Kisan Call Centre: 1800-180-1551 (toll free).")
    return t, []


def _seed(lang, ctx):
    g = ctx.get("stage") or {}
    kb = _kb()
    first = (kb.get("stages", {}).get("list") or [{}])[0]
    t = (first.get("prevent_en") or "")
    if g.get("sowing_date"):
        t = ((f"बुवाई {g['sowing_date']} दर्ज है। " if _hi(lang) else f"Sowing is recorded as {g['sowing_date']}. ") + t)
    return t or (("बीज के बारे में स्रोतों में इतना ही है।" if _hi(lang) else "The sources say no more about seed here.")), ["knowledge base"]


def _capability(lang, ctx):
    return (_help_hi() if _hi(lang) else _help_en()), []


def _greeting(lang, ctx):
    s = _scan(ctx)
    t = ("नमस्ते! खेत के बारे में कुछ भी पूछिए।" if _hi(lang) else "Hello. Ask me anything about this field.")
    if s and (s.get("result") or {}).get("status") == "ok":
        d = s["result"]["disease"]
        t += (f" आख़िरी स्कैन में {_dname(d, 'hi')} दिखा था।" if _hi(lang) else f" Your last scan looked like {d.lower()}.")
    return t, (["scan"] if s else [])


def _identity(lang, ctx):
    t = ("मैं इस डैशबोर्ड का फसल-स्वास्थ्य सहायक हूँ। मैं इंटरनेट से नहीं, आपके स्कैन, सेंसर और ICRISAT/TNAU की "
         "प्रकाशित सलाह से जवाब देता हूँ।" if _hi(lang) else
         "I am the crop health assistant in this dashboard. I answer from your scans, your sensors and published "
         "ICRISAT and TNAU advice, not from the internet.")
    return t, []


@with_subject
def _about(lang, ctx, subject=None):
    """What is X: the sourced description of a disease, nutrient or pest."""
    kb = _kb()
    if subject and subject[0] == "nutrient":
        n = (kb.get("nutrients") or {}).get(subject[1]) or {}
        sym = n.get("symptom_hi") if _hi(lang) and n.get("symptom_hi") else n.get("symptom_en")
        fix = n.get("fix_hi") if _hi(lang) and n.get("fix_hi") else n.get("fix_en")
        if sym:
            return f"{n.get('name_en', subject[1])}: {sym} {fix or ''}".strip(), ["knowledge base"]
    name = _subject_disease(ctx, subject)
    f = (kb.get("disease_facts") or {}).get(name or "")
    if not f:
        return _result(lang, ctx)
    bits = [f.get("spread_en"), f.get("untreated_en")]
    t = f"{name}: " + " ".join(b for b in bits if b)
    if f.get("cycle_days"):
        t += (f" एक चक्र लगभग {f['cycle_days']} दिन का है।" if _hi(lang)
              else f" One infection cycle is about {f['cycle_days']} days.")
    return t, ["knowledge base"]
