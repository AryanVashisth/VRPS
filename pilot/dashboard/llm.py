"""Conversational answers from Claude, grounded in this farm's own data.

The keyword assistant in `assistant.py` understands ten fixed question types and
answers each with the same template. This module sends the farmer's question, the
conversation so far and a JSON pack of **this farm's measurements** to Claude, so the
farmer can ask anything and follow up in their own words.

Two rules decide what it is allowed to say, and both are enforced in the system
prompt and in the data it is given:

* It answers from the JSON pack only. The pack holds the latest scan, the symptom
  area, the crop stage, the soil NPK and moisture, the weather window, the spread
  forecast, the sourced treatment lines and the yield figures with their citations.
  Nothing else is sent, so there is nothing else to answer from.
* It never invents. Doses, products and loss percentages come from the pack, with the
  publication that states them; anything missing is reported as missing, not guessed.

No credentials, no network, no Claude: the caller falls back to `assistant.py`, and
the dashboard says which of the two answered.

Three engines, tried in this order:

* **Claude** - needs `pip install anthropic` and ANTHROPIC_API_KEY (or `ant auth login`).
  Model: VRPS_LLM_MODEL (default claude-opus-5-5; claude-haiku-5-5 is cheaper and faster).
* **A local model through Ollama** - no key, no account, no internet, free: install Ollama and
  run one model (`ollama pull llama3.2`). This module finds it at 127.0.0.1:11434 by itself.
  Host: VRPS_OLLAMA_URL. Model: VRPS_LOCAL_MODEL (default: whichever model is installed).
* **Neither** - `assistant.py` answers from the farm's data and the knowledge base.

Off: VRPS_LLM=off
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

MODEL = os.environ.get("VRPS_LLM_MODEL") or "claude-opus-5-5"
OLLAMA = (os.environ.get("VRPS_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
LOCAL_MODEL = os.environ.get("VRPS_LOCAL_MODEL") or ""
_LOCAL_CACHE: Dict[str, Any] = {"at": 0.0, "model": None}
MAX_HISTORY = 12          # question/answer messages kept, newest last
MAX_TOKENS = 1200
TIMEOUT_S = 45.0

SYSTEM = """You are the crop health assistant inside VRPS, a pearl millet (bajra) farm dashboard in India.
You speak with the farmer who owns this field.

WHAT YOU KNOW
A JSON pack of this farm's own measurements is given to you in the first user message of every
conversation: the latest photo scan, the crop stage, soil NPK, soil moisture, the weather forecast,
the spread forecast, treatment lines quoted from ICRISAT and TNAU, and yield figures with their
sources. That pack is the only thing you know about this farm.

RULES, IN ORDER OF IMPORTANCE
1. Answer only from the pack. If the pack does not hold the answer, say plainly what is missing and
   what the farmer can do to get it (take a photo, set the sowing date, connect the soil sensor).
   Never fill a gap from general knowledge.
2. Never invent a pesticide, a dose, a waiting period before harvest, an approval or a price. Only
   repeat a product and dose that appear in the pack, and say they come from ICRISAT or TNAU. Always
   add that the label on the pack the farmer buys comes first.
3. A model's reading of a photo is not a confirmed diagnosis. Use the confidence in the pack, and say
   "the photo looks like X" rather than "your crop has X". If `not_millet` or the photo quality failed,
   say the photo could not be read.
4. Percentages of leaf area in one photo are not the percentage of the field affected. Do not convert
   one into the other.
5. Give numbers only where the pack gives them, with the same precision. No invented precision, no
   guaranteed yields.

HOW TO SPEAK
Short. Four sentences or fewer unless the farmer asks for detail, because the answer is often read
aloud. Plain words a farmer uses, no jargon, no markdown, no bullet characters, no headings.
Reply in the language the question is asked in: Hindi question, Hindi answer (Devanagari); Hinglish
question, Hindi answer; English question, English answer. Keep product names and units as they are.
Be direct: lead with the answer, then the one thing to do next.
If the farmer asks about something outside this field and this crop, say that is outside what you can
see, in one sentence, and offer what you do have."""


class Unavailable(RuntimeError):
    """No Claude available: no SDK, no credentials, or the call failed."""


def _flag_off() -> bool:
    return (os.environ.get("VRPS_LLM") or "").strip().lower() in {"off", "0", "false", "no"}


def local_model() -> Optional[str]:
    """A model served by Ollama on this machine, if one is installed. Checked every 30 s."""
    now = time.time()
    if now - _LOCAL_CACHE["at"] < 30:
        return _LOCAL_CACHE["model"]
    _LOCAL_CACHE["at"] = now
    _LOCAL_CACHE["model"] = None
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=0.6) as r:
            names = [m.get("name") for m in json.load(r).get("models", []) if m.get("name")]
    except Exception:  # noqa: BLE001  - not installed, not running: both mean "no local model"
        return None
    if LOCAL_MODEL:
        _LOCAL_CACHE["model"] = LOCAL_MODEL if LOCAL_MODEL in names else None
    elif names:
        _LOCAL_CACHE["model"] = names[0]
    return _LOCAL_CACHE["model"]


def available() -> Dict[str, Any]:
    """Which engine will answer, and why. Safe to call on every request."""
    if _flag_off():
        return {"ok": False, "engine": "offline", "model": None,
                "reason": "Conversational answers are switched off (VRPS_LLM=off)."}
    have_sdk, why = True, None
    try:
        import anthropic  # noqa: F401
    except ImportError:
        have_sdk, why = False, "The anthropic package is not installed (pip install anthropic)."
    if have_sdk and (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                     or os.path.isdir(os.path.expanduser("~/.config/anthropic"))):
        return {"ok": True, "engine": "claude", "model": MODEL, "reason": None}
    if have_sdk:
        why = "No Anthropic credentials. Run 'ant auth login', or set ANTHROPIC_API_KEY."
    lm = local_model()
    if lm:
        return {"ok": True, "engine": "local", "model": lm, "reason": None}
    return {"ok": False, "engine": "offline", "model": None,
            "reason": why + " No local model either (install Ollama and pull one to chat without a key)."}


# --------------------------------------------------------------------------- the data pack

def _plain(value: Any, depth: int = 0) -> Any:
    """JSON-safe copy: drops images, bytes and anything too deep to be worth sending."""
    if depth > 6:
        return None
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in {"image", "images", "heatmap", "cam", "thumb", "photo", "data_url"} or isinstance(v, (bytes, bytearray)):
                continue
            p = _plain(v, depth + 1)
            if p is not None and p != [] and p != {}:
                out[k] = p
        return out
    if isinstance(value, (list, tuple)):
        return [_plain(v, depth + 1) for v in list(value)[:20]]
    return str(value)


def pack(ctx: Dict[str, Any]) -> str:
    """The farm's data as compact JSON. Keys are self-describing on purpose."""
    return json.dumps(_plain(ctx), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _used(ctx: Dict[str, Any]) -> List[str]:
    """What of the farm's data was actually available in this pack, for the 'from:' line."""
    names = {"scan": "latest scan", "forecast": "spread forecast", "stage": "crop stage",
             "soil": "soil NPK (Module 1)", "moisture": "soil moisture (Module 2)", "spray": "weather forecast",
             "treatment": "advice (TNAU / ICRISAT)", "yield": "yield impact", "differential": "symptom check",
             "timeline": "scan history", "alerts": "nearby reports", "calendar": "crop calendar"}
    out = []
    for key, label in names.items():
        v = ctx.get(key)
        if v and (not isinstance(v, dict) or v.get("available") is not False):
            out.append(label)
    return out


# --------------------------------------------------------------------------- the call

def answer(question: str, lang: str, ctx: Dict[str, Any], history: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    """Ask Claude the farmer's question against this farm's data.

    history is the conversation so far, oldest first: [{"role": "user"|"assistant", "text": ...}].
    Raises Unavailable when there is no Claude to ask; the caller then uses assistant.py.
    """
    state = available()
    if not state["ok"]:
        raise Unavailable(state["reason"])
    turns_in = history or []
    if state["engine"] == "local":
        return _ollama(question, lang, ctx, turns_in, state["model"])
    import anthropic

    turns = [h for h in turns_in if h.get("text") and h.get("role") in {"user", "assistant"}][-MAX_HISTORY:]
    while turns and turns[0]["role"] != "user":        # a conversation starts with the farmer
        turns.pop(0)
    # The data pack rides on the first user message so the stable system prompt stays cacheable.
    messages: List[Dict[str, Any]] = []
    first = f"FARM DATA (JSON, this farm only):\n{pack(ctx)}\n\nQuestion: "
    if turns:
        messages.append({"role": "user", "content": first + turns[0]["text"]})
        for h in turns[1:]:
            messages.append({"role": h["role"], "content": h["text"]})
        if messages[-1]["role"] == "user":             # the browser already appended this question
            messages.append({"role": "assistant", "content": "…"})
        messages.append({"role": "user", "content": question})
    else:
        messages.append({"role": "user", "content": first + question})

    client = anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=1)
    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "low"},           # a farmer is waiting; this is a chat turn
            messages=messages,
        )
    except anthropic.AuthenticationError as exc:
        raise Unavailable("The Anthropic credentials were refused.") from exc
    except anthropic.RateLimitError as exc:
        raise Unavailable("Claude is rate limited right now.") from exc
    except anthropic.APIStatusError as exc:
        raise Unavailable(f"Claude returned an error ({exc.status_code}).") from exc
    except anthropic.APIConnectionError as exc:
        raise Unavailable("Claude could not be reached (no internet?).") from exc

    if resp.stop_reason == "refusal":
        raise Unavailable("Claude declined to answer that one.")
    text = "\n".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()
    if not text:
        raise Unavailable("Claude sent an empty answer.")
    return {"text": text, "used": _used(ctx), "engine": "claude", "model": resp.model,
            "speech_lang": "hi-IN" if lang == "hi" else "en-IN", "intent": None}


def _messages(question: str, ctx: Dict[str, Any], history: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """The farm pack on the first message, then the conversation, then the new question."""
    turns = [h for h in history if h.get("text") and h.get("role") in {"user", "assistant"}][-MAX_HISTORY:]
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    first = f"FARM DATA (JSON, this farm only):\n{pack(ctx)}\n\nQuestion: "
    if not turns:
        return [{"role": "user", "content": first + question}]
    out = [{"role": "user", "content": first + turns[0]["text"]}]
    out += [{"role": h["role"], "content": h["text"]} for h in turns[1:]]
    if out[-1]["role"] == "user":
        out.append({"role": "assistant", "content": "…"})
    out.append({"role": "user", "content": question})
    return out


def _ollama(question: str, lang: str, ctx: Dict[str, Any], history: List[Dict[str, str]], model: str) -> Dict[str, Any]:
    """The same conversation, answered by a model running on this machine. No key, no internet."""
    body = {"model": model, "stream": False, "options": {"temperature": 0.2, "num_predict": 400},
            "messages": [{"role": "system", "content": SYSTEM}] + _messages(question, ctx, history)}
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            data = json.load(r)
    except urllib.error.HTTPError as exc:
        raise Unavailable(f"The local model returned an error ({exc.code}).") from exc
    except Exception as exc:  # noqa: BLE001  - socket timeouts, Ollama stopped mid-answer
        raise Unavailable(f"The local model could not be reached ({type(exc).__name__}).") from exc
    text = ((data.get("message") or {}).get("content") or "").strip()
    if not text:
        raise Unavailable("The local model sent an empty answer.")
    return {"text": text, "used": _used(ctx), "engine": "local", "model": model,
            "speech_lang": "hi-IN" if lang == "hi" else "en-IN", "intent": None}
