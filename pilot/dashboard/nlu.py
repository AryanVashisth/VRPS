"""Understanding the farmer's question without a language model.

This is the brain behind the voice assistant when no model is available. It is not a
language model and does not pretend to be one: it reads a question, works out what it
is about, and answers from this farm's own measurements and from the sourced knowledge
base (`crop_health_kb.json`). Everything it says is either a measurement or a quoted
line with its publication; nothing is generated.

How a question is understood, in four steps:

1. **Normalise.** Devanagari and romanised Hindi are folded onto the same skeleton, so
   इलाज, ilaaj, ilaj and ilaz all become "ilaj"; English words are lightly stemmed.
2. **Concepts.** Words become concept tags through `SYNONYMS` (dawa/medicine/spray ->
   `treat`, peela/yellow -> `yellowing`, kab/when -> `q_when`). A concept can come from
   either language, because farmers mix them in one sentence.
3. **Topics.** Each topic card lists the concepts it answers and is scored against the
   question; question words ("how much", "when") push matching cards up. The winner
   runs a handler that builds the answer from live data.
4. **Fallback to the book.** If no topic is confident, the question is matched against
   the knowledge base sentence by sentence (BM25) and the best sourced line is read
   back with its source. If even that is weak, it asks which of the two closest topics
   the farmer meant, instead of listing everything it can do.

It also remembers the conversation: "and how do I stop it?" keeps the disease from the
previous answer, and "what about zinc?" switches the subject.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- normalising

# Devanagari -> latin skeleton. Rough on purpose: it only has to make the Hindi spelling
# and the romanised spelling of the same word land on the same string.
_DEVA = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l", "क्ष": "ksh", "त्र": "tr", "ज्ञ": "gy",
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ृ": "ri",
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "ं": "n", "ँ": "n", "ः": "", "्": "", "़": "", "ऑ": "o", "ॉ": "o",
}


_MATRA = set("ािीुूेैोौृंँः़्")       # vowel signs, nasal marks, virama


def _latin(text: str) -> str:
    """Devanagari -> latin skeleton, with the inherent 'a' a consonant carries."""
    chars = unicodedata.normalize("NFC", text)
    out = []
    for i, ch in enumerate(chars):
        mapped = _DEVA.get(ch)
        if mapped is None:
            out.append(ch)
            continue
        out.append(mapped)
        is_consonant = "\u0915" <= ch <= "\u0939" or ch in "\u0958\u0959\u095a\u095b\u095c\u095d\u095e\u095f\u0933"
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        # the inherent 'a' is silent at the end of a word: कमी -> kami, but जिंक -> jink
        prv = chars[i - 1] if i else ""
        alone = not prv.strip() and (not nxt.strip() or _DEVA.get(nxt) is None)
        if is_consonant and nxt not in _MATRA and (alone or (nxt.strip() and _DEVA.get(nxt) is not None)):
            out.append("a")                            # कमी -> kami, न -> na, but जिंक -> jink
    return "".join(out)


def stem(word: str) -> str:
    """One spelling for the many ways a farmer writes the same word."""
    w = _latin(word).lower()
    w = re.sub(r"[^a-z0-9]", "", w)
    if not w:
        return ""
    w = w.replace("aa", "a").replace("ee", "i").replace("oo", "u").replace("ie", "i")
    w = w.replace("z", "j").replace("w", "v").replace("ph", "f").replace("y", "i")
    w = re.sub(r"(.)\1+", r"\1", w)                       # kkh -> kh, mein -> men
    for suf in ("iyon", "ongi", "onge", "unga", "enge", "ega", "egi", "ness", "ous", "ful", "ing", "ies", "ed",
                "ka", "ki", "ke", "ko", "se", "me", "hai", "hain", "ho", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    return w


def tokens(text: str) -> List[str]:
    return [t for t in (stem(w) for w in re.split(r"[\s,.;:!?/()\"'-]+", text or "")) if t]


# --------------------------------------------------------------------------- concepts
# One concept, every way it is said (English, Hindi, Hinglish). Keys are stems.
SYNONYMS: Dict[str, Sequence[str]] = {
    # subjects
    "disease": ["disease", "bimari", "bimar", "rog", "sick", "infection", "illness", "problem", "dikat", "dikkat",
                "kharab", "wrong", "galat", "samasya", "trouble", "lesion", "spot", "dhabba", "daag", "patch"],
    "rust": ["rust", "ratua", "ratuva", "jang", "pila dhaba"],
    "blast": ["blast", "jhulsa", "blaast"],
    "mildew": ["mildew", "downy", "jogia", "mridu", "asita", "greenear", "haritbal"],
    "ergot": ["ergot", "chipchipa", "honeydew", "madhusrav"],
    "smut": ["smut", "kanda", "kand"],
    "healthy": ["healthy", "swasth", "tandurust"],
    "nutrient": ["nutrient", "poshak", "khad", "urvarak", "fertilizer", "fertiliser", "manure", "gobar", "compost",
                 "deficiency", "kami", "npk"],
    "nitrogen": ["nitrogen", "urea", "naitrojan"],
    "phosphorus": ["phosphorus", "dap", "fosfor", "phosphate"],
    "potassium": ["potassium", "potash", "potas", "mop"],
    "zinc": ["zinc", "jasta", "jink", "znso"],
    "iron": ["iron", "loha", "ferus", "ayarn"],
    "pest": ["pest", "kit", "kida", "kide", "insect", "worm", "sundi", "larva", "borer", "maki", "fly", "midge", "bug"],
    "soil": ["soil", "mitti", "mati", "jamin", "zameen", "bhumi", "npk"],
    "water": ["water", "pani", "irrigation", "sinchai", "moisture", "nami", "dry", "sukha", "wet", "gila"],
    "weather": ["weather", "mausam", "rain", "barish", "varsha", "wind", "hawa", "humidity", "nami", "temperature",
                "garmi", "thand", "forecast", "purvanuman", "cloud", "badal"],
    "crop": ["crop", "fasal", "bajra", "bajri", "millet", "cumbu", "pearl", "plant", "poudha", "poda", "ped"],
    "leaf": ["leaf", "leaves", "pata", "pati", "patte"],
    "seed": ["seed", "bij", "variety", "kism", "hybrid", "sankar", "boai", "bona", "sowing", "buvai", "sow"],
    "grain": ["grain", "dana", "anaj", "earhead", "balli", "bal", "sitta", "panicle", "harvest", "katai"],
    # what the farmer wants to know
    "treat": ["treat", "ilaj", "upchar", "dava", "medicine", "spray", "chidkav", "chhidkav", "cure", "remedy",
              "control", "rokna", "rok", "stop", "manage", "fungicide", "kavaknashi"],
    "organic": ["organic", "jaivik", "natural", "prakritik", "nonchemical", "bina", "desi", "neem", "biological"],
    "spread": ["spread", "fail", "phail", "faila", "badhna", "badh", "contagious", "others", "dusre", "baki",
               "risk", "khatra", "jokhim"],
    "yield": ["yield", "upaj", "paidavar", "production", "utpadan", "nuksan", "loss", "damage", "kitna kam"],
    "cost": ["cost", "kharch", "lagat", "price", "kimat", "paisa", "rupee", "rupaya", "mahnga", "sasta", "budget"],
    "stage": ["stage", "avastha", "growth", "vridhi", "calendar", "din", "day", "age", "umar", "flower", "ful",
              "tiller", "kalla", "dough", "pakna", "maturity"],
    "scan": ["scan", "photo", "foto", "tasvir", "image", "picture", "camera", "kaimra", "check", "janch", "test"],
    "result": ["result", "natija", "parinam", "diagnosis", "nidan", "konsi", "kaunsi", "konsa"],
    "why": ["why", "kyun", "kyon", "karan", "vajah", "cause", "reason"],
    "safety": ["safety", "dangerous", "harmful", "nuksandeh", "suraksha", "mask", "gloves", "dastane", "poison", "jahar", "danger", "khatarnak", "ppe",
               "label", "lebal", "waiting", "pretarvesht", "harvest interval"],
    "expert": ["expert", "visheshagya", "kvk", "scientist", "vaigyanik", "officer", "adhikari", "call", "phone",
               "help", "madad", "sahayata", "kisan"],
    "alert": ["alert", "chetavni", "outbreak", "prakop", "nearby", "pas", "padosi", "village", "gaon", "area", "ilaka"],
    "history": ["history", "itihas", "timeline", "samayrekha", "before", "pehle", "last", "pichla", "trend",
                "improve", "sudhar", "worse", "bigad", "compare", "tulna", "better", "behtar", "progress"],
    "yellowing": ["yellow", "pila", "peela", "peeli", "pili", "pale", "halka", "white", "safed", "red", "lal",
                  "purple", "baingani", "brown", "bhura", "dry", "sukh", "burnt", "jhulas", "curl", "murjha", "wilt"],
    "future": ["future", "bhavishya", "nothing", "kuch na", "ignore", "chhod", "left", "projection", "picture"],
    "rescan": ["again", "dobara", "phir", "next", "agla", "repeat", "wapas"],
    "capability": ["options"],
    "greeting": ["hello", "namaste", "namaskar", "salam", "thanks", "dhanyavad", "shukriya", "bye", "alvida"],
    "identity": [],
    # question shape
    "q_when": ["when", "kab", "time", "samay", "today", "aj", "aaj", "tomorrow", "kal", "now", "abhi"],
    "q_howmuch": ["howmuch", "kitna", "dose", "kitni", "kitne", "quantity", "matra", "dose", "khurak", "gram", "kg", "litre",
                  "percent", "pratishat"],
    "q_how": ["how", "kaise", "kaisa", "tarika", "method", "vidhi"],
    "q_should": ["should", "chahiye", "karu", "kare", "karna", "sakta", "sakte", "zaruri", "jaruri"],
    "q_what": ["what", "kya", "kaunsa", "which"],
    "yes": ["yes", "ha", "han", "ji", "haan", "ok", "thik", "sahi", "yep", "yup"],
    "no": ["no", "nahi", "na", "nope"],
}

PHRASES: Dict[str, List[str]] = {   # phrase -> concepts; multi-word SYNONYMS entries are added below
    # phrase -> concepts. Matched on the stemmed sentence, so spelling varies freely.
    "what can you do": ["capability"], "what do you do": ["capability"], "can you help": ["capability"],
    "kya kar sakte": ["capability"], "kya kar sakta": ["capability"], "aap kya": ["capability"],
    "who are you": ["identity"], "tum kaun": ["identity"], "aap kaun": ["identity"], "your name": ["identity"],
    "how did": ["why"], "kaise hua": ["why"], "kaise lagi": ["why"], "kahan se": ["why"],
    "do nothing": ["future"], "kuch na": ["future"], "kuch nahi": ["future"], "na karu": ["future"],
    "left as it is": ["future"], "chhod du": ["future"], "chod du": ["future"], "agar nahi": ["future"],
    "how much": ["q_howmuch"], "kitna": ["q_howmuch"], "per acre": ["q_howmuch"], "per hectare": ["q_howmuch"],
    "spray today": ["treat", "q_when"], "aaj chhidkav": ["treat", "q_when"], "aaj spray": ["treat", "q_when"],
    "kaun si bimari": ["result", "disease"], "kya bimari": ["result", "disease"], "what disease": ["result", "disease"],
    "what is wrong": ["result", "disease"], "kya dikkat": ["result", "disease"], "kya hua": ["result", "disease"],
    "scan again": ["rescan", "scan"], "dobara scan": ["rescan", "scan"], "phir se scan": ["rescan", "scan"],
    "without chemical": ["organic"], "bina dawa": ["organic"], "bina rasayan": ["organic"], "no chemical": ["organic"],
    "pre harvest": ["safety"], "waiting period": ["safety"], "kitne din baad katai": ["safety"],
    "near me": ["alert"], "mere pas": ["alert"], "my village": ["alert"], "mere gaon": ["alert"],
    "soil test": ["soil"], "mitti ki janch": ["soil"],
    "getting better": ["history"], "getting worse": ["history"], "pehle se": ["history"],
    "look like": ["about"], "kaisa dikhta": ["about"], "kaise dikhti": ["about"], "tell me about": ["about"],
    "ke bare mein": ["about"], "what is": ["about"], "kya hota": ["about"],
}

# stem -> concepts (built once). A multi-word entry becomes a phrase, never loose words:
# "harvest interval" must not make "harvest" alone mean safety.
_CONCEPT_OF: Dict[str, List[str]] = {}
for _concept, _words in SYNONYMS.items():
    for _w in _words:
        if " " in _w:
            PHRASES.setdefault(_w, []).append(_concept)
        else:
            _CONCEPT_OF.setdefault(stem(_w), []).append(_concept)

_PHRASE_OF: Dict[tuple, List[str]] = {}

_PHRASE_OF.update({tuple(stem(w) for w in k.split()): v for k, v in PHRASES.items()})

PRONOUNS = {stem(w) for w in ["it", "this", "that", "iska", "isko", "ise", "uska", "usko", "yeh", "ye", "wo", "voh",
                              "isme", "usme", "inka", "same", "aur", "more", "and"]}


def concepts(text: str) -> Tuple[List[str], List[str]]:
    """(concept tags, word stems) for a question."""
    toks = tokens(text)
    tags: List[str] = []
    for t in toks:
        tags.extend(_CONCEPT_OF.get(t, []))
    for raw in re.split(r"[\s,.;:!?/()\"'-]+", text or ""):
        if raw in ("N", "P", "K"):                     # a bare capital letter, as on a soil report
            tags.extend([{"N": "nitrogen", "P": "phosphorus", "K": "potassium"}[raw], "nutrient"])
    for tag in list(tags):                             # "zinc" is also a nutrient question
        if tag in SUBJECTS:
            tags.append(SUBJECTS[tag][0])
    for words, found in _PHRASE_OF.items():            # phrases the single words would miss
        n = len(words)
        if any(tuple(toks[i:i + n]) == words for i in range(len(toks) - n + 1)):
            tags.extend(found)
    return tags, toks


# --------------------------------------------------------------------------- topic cards

class Topic:
    """One thing the assistant can answer, and how strongly a question points at it."""

    def __init__(self, key: str, need: Sequence[str], lift: Sequence[str] = (), weight: float = 1.0):
        self.key, self.need, self.lift, self.weight = key, set(need), set(lift), weight

    def score(self, tags: Sequence[str]) -> float:
        have = set(tags)
        hit = self.need & have
        if not hit:
            return 0.0
        coverage = len(hit) / len(self.need)
        s = 1.5 * coverage + 0.8 * len(hit) + 0.35 * len(self.lift & have)
        return s * self.weight


TOPICS: List[Topic] = [
    Topic("result", ["result"], ["disease", "q_what", "scan", "leaf"], 1.1),
    Topic("result", ["result", "disease"], ["q_what", "scan", "leaf"], 1.1),
    Topic("about", ["about"], ["disease", "nutrient", "pest", "q_what"], 1.2),
    Topic("why", ["why"], ["disease", "result"], 1.25),
    Topic("treatment", ["treat"], ["q_what", "q_how", "q_should", "disease"], 1.1),
    Topic("organic", ["organic"], ["treat", "q_how"], 1.4),
    Topic("spray_weather", ["treat", "q_when"], ["weather"], 1.5),
    Topic("weather", ["weather"], ["q_when", "q_what"], 1.0),
    Topic("spread", ["spread"], ["disease", "q_how", "q_when"], 1.1),
    Topic("future", ["future"], ["disease", "yield"], 1.3),
    Topic("yield", ["yield"], ["q_howmuch", "grain"], 1.2),
    Topic("cost", ["cost"], ["q_howmuch", "treat"], 1.3),
    Topic("dose", ["q_howmuch", "treat"], ["q_how"], 1.4),
    Topic("stage", ["stage"], ["q_what", "crop", "q_when"], 1.0),
    Topic("nutrient", ["nutrient"], ["q_what", "soil", "leaf"], 1.0),
    Topic("nutrient", ["yellowing"], ["leaf", "nutrient", "crop"], 1.15),
    Topic("soil", ["soil"], ["q_what", "nutrient", "q_howmuch"], 1.25),
    Topic("water", ["water"], ["q_when", "q_howmuch", "q_should"], 1.1),
    Topic("pest", ["pest"], ["q_what", "treat"], 1.2),
    Topic("safety", ["safety"], ["treat", "q_how"], 1.4),
    Topic("scan", ["scan"], ["q_how", "q_when"], 1.0),
    Topic("rescan", ["rescan", "scan"], ["q_when"], 1.5),
    Topic("history", ["history"], ["crop", "disease", "q_how"], 1.25),
    Topic("alert", ["alert"], ["disease"], 1.3),
    Topic("expert", ["expert"], ["q_how", "help"], 1.3),
    Topic("seed", ["seed"], ["q_what", "q_when"], 1.1),
    Topic("capability", ["capability"], [], 0.8),
    Topic("greeting", ["greeting"], [], 1.6),
    Topic("identity", ["identity"], [], 1.6),
]

# a disease/nutrient/pest named in the question pins the subject of the answer
SUBJECTS = {"rust": ("disease", "Rust"), "blast": ("disease", "Blast"), "mildew": ("disease", "Downy mildew"),
            "ergot": ("disease", "Ergot"), "smut": ("disease", "Smut"), "healthy": ("disease", "Healthy"),
            "nitrogen": ("nutrient", "N"), "phosphorus": ("nutrient", "P"), "potassium": ("nutrient", "K"),
            "zinc": ("nutrient", "Zn"), "iron": ("nutrient", "Fe")}

CLEAR = 1.4          # a topic this strong answers on its own
GAP = 0.45           # ...unless the runner-up is this close, and both are plausible


def read(question: str, state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What the farmer asked: topic, subject, confidence, and the runner-up."""
    tags, toks = concepts(question)
    scored = sorted(((t.score(tags), t.key) for t in TOPICS), reverse=True)
    best, second = scored[0], (scored[1] if len(scored) > 1 else (0.0, None))
    subject = next(((kind, name) for tag, (kind, name) in SUBJECTS.items() if tag in tags), None)
    prev = (state or {}).get("topic")
    follow = bool(PRONOUNS & set(toks)) and best[0] < CLEAR
    if best[0] == 0 and prev and (follow or len(toks) <= 3):
        best = (CLEAR, prev)                    # "aur?" / "isko?" continues the last answer
    if subject is None and (state or {}).get("subject") and (follow or best[0] >= CLEAR):
        subject = tuple((state or {})["subject"])
    return {"topic": best[1] if best[0] > 0 else None, "score": round(best[0], 2),
            "second": second[1] if second[0] > 0 else None, "second_score": round(second[0], 2),
            "subject": subject, "tags": sorted(set(tags)), "tokens": toks,
            "confident": best[0] >= CLEAR and (best[0] - second[0]) >= GAP}


# --------------------------------------------------------------------------- the book (BM25)

class Book:
    """Every sentence of the knowledge base, searchable. Answers quote; they never invent."""

    def __init__(self, units: List[Dict[str, Any]]):
        self.units = units
        self.docs = [tokens(u["text_en"] + " " + u.get("keywords", "")) for u in units]
        self.df: Dict[str, int] = {}
        for d in self.docs:
            for t in set(d):
                self.df[t] = self.df.get(t, 0) + 1
        self.avg = (sum(len(d) for d in self.docs) / len(self.docs)) if self.docs else 1.0
        self.n = max(1, len(self.docs))

    def search(self, question: str, limit: int = 3) -> List[Tuple[float, Dict[str, Any]]]:
        q = tokens(question)
        out = []
        for doc, unit in zip(self.docs, self.units):
            if not doc:
                continue
            score, length = 0.0, len(doc)
            for t in set(q):
                tf = doc.count(t)
                if not tf:
                    continue
                idf = math.log(1 + (self.n - self.df.get(t, 0) + 0.5) / (self.df.get(t, 0) + 0.5))
                score += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * length / self.avg))
            if score > 0:
                out.append((round(score, 3), unit))
        out.sort(key=lambda x: -x[0])
        return out[:limit]


def build_book(kb: Dict[str, Any]) -> Book:
    """Turn the knowledge base into searchable sentences, each with its source."""
    u: List[Dict[str, Any]] = []

    def add(text_en, text_hi, source, topic, keywords=""):
        if isinstance(text_en, (list, tuple)):          # some KB fields hold several lines
            text_en = " ".join(str(x) for x in text_en)
        if isinstance(text_hi, (list, tuple)):
            text_hi = " ".join(str(x) for x in text_hi)
        if text_en:
            u.append({"text_en": text_en, "text_hi": text_hi or None, "source": source,
                      "topic": topic, "keywords": keywords})

    for name, f in kb.get("disease_facts", {}).items():
        src = (f.get("loss_sources") or [f.get("source")] or [None])[0]
        for field, kw in (("spread_en", "spread how fast"), ("untreated_en", "if nothing is done"),
                          ("treated_en", "after treatment"), ("yield_loss_en", "yield loss percent")):
            add(f.get(field), None, f.get("source") or src, "disease", f"{name} {kw}")
    for sym, n in kb.get("nutrients", {}).items():
        if not isinstance(n, dict):
            continue
        add(n.get("symptom_en"), n.get("symptom_hi"), n.get("source"), "nutrient", f"{sym} {n.get('name_en', '')} deficiency symptom")
        add(n.get("fix_en"), n.get("fix_hi"), n.get("source"), "nutrient", f"{sym} {n.get('name_en', '')} correction dose")
    for pid, p in kb.get("pests", {}).items():
        add(p.get("symptom_en"), None, p.get("source"), "pest", f"{p.get('name_en', pid)} damage")
        add(p.get("cultural_en"), None, p.get("source"), "pest", f"{p.get('name_en', pid)} control without chemicals")
    for st in kb.get("stages", {}).get("list", []):
        for field, kw in (("watch_en", "what to look for"), ("prevent_en", "prevention"), ("nutrient_en", "nutrients")):
            add(st.get(field), None, "project", "stage", f"{st.get('name_en', '')} stage {kw}")
    tr = kb.get("treatments", {})
    for pid, p in (tr.get("products") or {}).items():
        add(f"{p.get('name_en', pid)}: {p.get('dose_en', '')} ({', '.join(p.get('for', []))}).", None,
            p.get("source"), "treatment", f"{pid} dose product spray fungicide")
    for line in (tr.get("non_chemical") or []):
        add(line, None, "tnau_cumbu_dm", "treatment", "without chemicals cultural organic")
    add(tr.get("ppe_en"), None, tr.get("ppe_source"), "safety", "safety clothing mask gloves")
    add(tr.get("water_volume_en"), None, tr.get("note_en") and "tnau_dec2026", "treatment", "how much water spray volume")
    add(kb.get("spray", {}).get("basis_en"), None, kb.get("spray", {}).get("source"), "spray", "when to spray weather wind rain")
    add((kb.get("nutrients", {}) or {}).get("_caveat_en"), None, (kb.get("nutrients", {}) or {}).get("_caveat_source"),
        "nutrient", "leaf symptoms soil test confirm")
    add(kb.get("yield_rule", {}).get("basis_en"), None, "project", "yield", "how the loss percentage is worked out")
    return Book(u)
