"""Gemini calls for the Food tab: meal photos, nutrition labels, barcodes, and spoken
(or typed) meal descriptions.

Why Gemini Flash-Lite and not `claude -p`: the Round A benchmark
(bench/food_photo.py) showed it is about as good at naming food, much faster,
and free, and it doesn't eat into the Pro usage the weekly coach needs.

Everything here is sync and raises FoodAIError with a message that can be shown
to me as-is. The routes in app/main.py turn it into {"error": "..."}.

Design notes:
- Gemini's `responseSchema` forces the JSON shape, so we never regex the answer.
- All numbers are PER 100 g. The app multiplies by grams itself, so a wrong
  portion guess is fixed by changing grams, not by redoing the macros.
- We still clean the answer: a model can return 0 g items, 3,000 kcal/100 g or
  protein > 100 g/100 g. Garbage in the food log is worse than a missing item.
"""

import base64
import json
import os
import re
import time

import httpx

from app import usage

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-flash-lite-latest"
TIMEOUT_S = 25        # a phone is waiting; Flash-Lite usually answers in 2-5 s
TOTAL_S = 35          # both tries together. The phone gives up at 45 s (AI_TIMEOUT_MS in
                      # food.js), so our own, clearer error has to arrive before that.
PING_TIMEOUT_S = 8
RETRY_PAUSE_S = 1.5   # one retry on 503/5xx (Google's "model overloaded" happens)


_last_error: tuple[float, str] | None = None   # (when, why) the latest call failed; None after a success
LAST_ERROR_KEEP_S = 600                        # older than this says nothing about now


class FoodAIError(Exception):
    """Something went wrong; str(e) is a short message fit for the UI."""


# ---------- prompts + schemas ----------

MEAL_PROMPT = """You are a nutrition assistant for someone in Israel logging their meals.
Look at this photo of a meal and list each SEPARATE food you can see.
For each item give:
- name: short English name
- name_he: the Hebrew name as an Israeli would write it, in the style of Israel's
  Tzameret nutrient database (food first, then preparation after a comma),
  e.g. "חזה עוף, צלוי", "אורז לבן, מבושל", "פיתה", "חומוס, ממרח", "קוטג' 5%".
- grams: your estimate of the weight as served (edible part only).
- kcal, protein, carbs, fat: values PER 100 g of that food (not for the portion).
Think in Israeli food: hummus, pita, schnitzel, cottage cheese, tahini, shakshuka,
Israeli salad, bourekas, ptitim, labane, etc.
Add oil, butter, tahini or dressing as its own item ONLY when the food visibly looks
oily, fried or dressed. Do not invent foods you can't see.
If there is no food in the photo, return an empty list."""

MEAL_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "name_he": {"type": "string"},
                    "grams": {"type": "number"},
                    "kcal": {"type": "number"},
                    "protein": {"type": "number"},
                    "carbs": {"type": "number"},
                    "fat": {"type": "number"},
                },
                "required": ["name", "name_he", "grams", "kcal", "protein", "carbs", "fat"],
            },
        },
    },
    "required": ["items"],
}

LABEL_PROMPT = """Read the nutrition facts label in this photo.
Israeli labels (Hebrew) have a column "ל-100 גרם" (per 100 g) and rows like
אנרגיה (קלוריות), חלבונים, פחמימות, שומנים. Always prefer the per-100 g column.
If ONLY per-serving values are visible, set per_100g_visible to false and give the
per-serving values plus the serving size in grams; do not convert yourself.
kcal is energy in kcal (not kJ). Use 0 for a value that is printed as 0 or "<0.5".
serving_g: the serving size in grams if printed, else 0.
name_guess: product name if visible on the photo, else "".
is_label: false if this photo is not a nutrition label at all."""

LABEL_SCHEMA = {
    "type": "object",
    "properties": {
        "is_label": {"type": "boolean"},
        "per_100g_visible": {"type": "boolean"},
        "kcal": {"type": "number"},
        "protein": {"type": "number"},
        "carbs": {"type": "number"},
        "fat": {"type": "number"},
        "serving_g": {"type": "number"},
        "name_guess": {"type": "string"},
    },
    "required": ["is_label", "per_100g_visible", "kcal", "protein", "carbs", "fat",
                 "serving_g", "name_guess"],
}

BARCODE_PROMPT = """Read the digits printed under the barcode in this photo
(EAN-13, EAN-8 or UPC-A). Return only the digits, no spaces.
Return an empty string if there is no barcode or you can't read every digit."""

BARCODE_SCHEMA = {
    "type": "object",
    "properties": {"digits": {"type": "string"}},
    "required": ["digits"],
}


SPOKEN_PROMPT = """You are a nutrition assistant for someone in Israel logging what they ate.
They describe it in their own words (Hebrew, English or a mix), e.g. "two eggs, my usual oats,
80 grams, and a pita with hummus". List each SEPARATE food they mention. For each item:
- name: short English name of the food only, no amount ("egg", not "2 eggs"; "cottage cheese 5%")
- name_he: the Hebrew name in the style of Israel's Tzameret nutrient database (food first,
  then preparation after a comma), e.g. "ביצה, מבושלת", "פיתה", "חומוס, ממרח", "קוטג' 5%".
- my_food_id: if the item is one of THEIR FOODS listed below (same food, even said differently,
  e.g. "my oats", "the usual yogurt", or a brand name), that food's id. Otherwise 0.
  Prefer their foods whenever it plausibly is one: people eat the same things all the time.
- amount_said: true if they gave an amount (grams, a count, "a bowl", "half"), else false.
- grams: the weight they ate. Use their number when they say grams. Convert counts and household
  measures (1 egg ~ 55 g, 1 pita ~ 90 g, 1 tbsp tahini ~ 15 g, 1 cup cooked rice ~ 160 g).
  If they gave no amount and it's one of their foods, use its usual grams; else a normal portion.
- kcal, protein, carbs, fat: values PER 100 g of that food (not for the portion).
Only list foods they actually said they ate. Ignore filler words and corrections they took back
("no wait, one pita, not two" = one pita).
Also return transcript: what they said, written out in the language they spoke, and meal:
"breakfast", "lunch", "dinner" or "snack" if they named the meal, else "".
If they didn't mention any food, return an empty list."""

SPOKEN_SCHEMA = {
    "type": "object",
    "properties": {
        "transcript": {"type": "string"},
        "meal": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "name_he": {"type": "string"},
                    "my_food_id": {"type": "integer"},
                    "amount_said": {"type": "boolean"},
                    "grams": {"type": "number"},
                    "kcal": {"type": "number"},
                    "protein": {"type": "number"},
                    "carbs": {"type": "number"},
                    "fat": {"type": "number"},
                },
                "required": ["name", "name_he", "my_food_id", "amount_said", "grams",
                             "kcal", "protein", "carbs", "fat"],
            },
        },
    },
    "required": ["transcript", "meal", "items"],
}


# ---------- the HTTP call ----------

def _mime_type(image: bytes) -> str:
    """Guess the image type from its first bytes (magic numbers), not from a filename."""
    if image[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if image[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        return "image/webp"
    # HEIC/HEIF: an ISO box "ftyp" at offset 4, brand like heic/heix/mif1
    if image[4:8] == b"ftyp" and image[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
        return "image/heic"
    raise FoodAIError("That file isn't a photo I can read (JPEG, PNG, HEIC or WebP).")


def _audio_mime_type(audio: bytes) -> str:
    """Same idea for voice recordings. iPhone Safari records AAC in an MP4 box ("ftyp"),
    which Gemini lists as audio/m4a; Chrome records WebM/Opus."""
    if audio[4:8] == b"ftyp":
        return "audio/m4a"
    if audio[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if audio[:4] == b"OggS":
        return "audio/ogg"
    if audio[:4] == b"RIFF" and audio[8:12] == b"WAVE":
        return "audio/wav"
    if audio[:3] == b"ID3" or audio[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mp3"
    if audio[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "audio/aac"
    raise FoodAIError("Couldn't read that recording. Try again, or type it instead.")


def _client() -> httpx.Client:
    """One place to build the client, so tests can swap in httpx.MockTransport."""
    return httpx.Client(timeout=TIMEOUT_S)


def _key_and_model() -> tuple[str, str]:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise FoodAIError("No GEMINI_API_KEY in .env, so food AI is off.")
    return key, os.environ.get("FOOD_AI_MODEL") or DEFAULT_MODEL


def _check_status(status: int, model: str) -> None:
    if status == 429:
        raise FoodAIError("Gemini's free quota is used up for now. Try again in a minute.")
    if status >= 500:
        raise FoodAIError("Gemini is busy, try again.")
    if status in (401, 403):
        raise FoodAIError("Gemini rejected the API key. Check GEMINI_API_KEY in .env.")
    if status == 404:
        raise FoodAIError(f"Gemini doesn't know the model '{model}'. Check FOOD_AI_MODEL.")
    if status != 200:
        raise FoodAIError(f"Gemini said no (HTTP {status}).")


def ping() -> None:
    """Raise FoodAIError if Gemini can't be used. Asks for the model's description, which
    checks the network, the key and the model name without using up any quota."""
    key, model = _key_and_model()
    with _client() as http:
        try:
            r = http.get(API_URL.format(model=model).removesuffix(":generateContent"),
                         headers={"x-goog-api-key": key}, timeout=PING_TIMEOUT_S)
        except httpx.TimeoutException:
            raise FoodAIError("Gemini isn't answering.") from None
        except httpx.HTTPError:
            raise FoodAIError("The server can't reach Gemini.") from None
    _check_status(r.status_code, model)


def _ask(image: bytes, prompt: str, schema: dict) -> dict:
    """Send one image + prompt to Gemini and return the parsed JSON answer."""
    if not image:
        raise FoodAIError("The photo is empty.")
    return _ask_parts([_inline(image, _mime_type(image)), {"text": prompt}], schema)


def _inline(data: bytes, mime: str) -> dict:
    return {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}


def _ask_parts(parts: list[dict], schema: dict) -> dict:
    """Send content parts (image/audio/text) to Gemini and return the parsed JSON answer."""
    global _last_error
    try:
        out = _call(parts, schema)
    except FoodAIError as e:
        _last_error = (time.monotonic(), str(e))
        raise
    _last_error = None
    return out


def last_error() -> str | None:
    """Why the latest call failed, if that was in the last 10 minutes (for food_health.py)."""
    if _last_error and time.monotonic() - _last_error[0] < LAST_ERROR_KEEP_S:
        return _last_error[1]
    return None


def _call(parts: list[dict], schema: dict) -> dict:
    key, model = _key_and_model()
    try:
        usage.check_limit()
    except usage.LimitReached as e:
        raise FoodAIError(str(e)) from None
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json",
                             "responseSchema": schema,
                             "temperature": 0.1},  # low: same photo, same answer
    }
    # The key goes in a header, never the URL (URLs end up in logs).
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}

    deadline = time.monotonic() + TOTAL_S
    with _client() as http:
        for attempt in (1, 2):
            left = max(1.0, deadline - time.monotonic())
            try:
                r = http.post(API_URL.format(model=model), json=body, headers=headers,
                              timeout=min(TIMEOUT_S, left))
            except httpx.TimeoutException:
                raise FoodAIError("Gemini took too long to answer. Try again.") from None
            except httpx.HTTPError:
                raise FoodAIError("Couldn't reach Gemini. Check the internet connection.") from None
            # 5xx = Google's side (503 "overloaded" is common): worth one more try.
            if r.status_code >= 500 and attempt == 1:
                time.sleep(RETRY_PAUSE_S)
                continue
            break

    _check_status(r.status_code, model)

    try:
        reply = r.json()
        usage.record_gemini("food", model, reply)
        text = reply["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        # Also covers a blocked answer (no "content") or cut-off JSON.
        raise FoodAIError("Gemini's answer didn't make sense. Try again.") from None


# ---------- cleanup helpers ----------

def _num(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if f == f else 0.0  # NaN -> 0


def _clamp(v, lo: float, hi: float) -> float:
    return max(lo, min(hi, _num(v)))


def _clean_per100(d: dict) -> dict:
    """Make per-100 g numbers physically possible.

    100 g of food can't hold more than 100 g of macros, and nothing beats pure
    fat (~900 kcal). If the macros add up to more than 100 g, scale them down
    together so their ratio (the useful part) survives.
    """
    p, c, f = (_clamp(d.get(k), 0, 100) for k in ("protein", "carbs", "fat"))
    total = p + c + f
    if total > 100:
        p, c, f = (x * 100 / total for x in (p, c, f))
    kcal = _clamp(d.get("kcal"), 0, 900)
    if kcal == 0 and total > 0:
        kcal = min(900, 4 * p + 4 * c + 9 * f)  # model forgot kcal: compute it
    return {"kcal": round(kcal, 1), "protein": round(p, 1),
            "carbs": round(c, 1), "fat": round(f, 1)}


# ---------- public API ----------

def analyze_meal(image: bytes, hint: str | None = None) -> list[dict]:
    """Photo of a plate -> [{name, name_he, grams, kcal, protein, carbs, fat}].

    Macros are per 100 g estimates; the caller matches name_he to the food DB
    and prefers the DB numbers when it finds a match.
    """
    prompt = MEAL_PROMPT
    if hint and hint.strip():
        # My note ("chicken is thigh, 2 pitas") beats what the model sees.
        prompt += f"\n\nNote from the person who ate it (trust it): {hint.strip()[:300]}"
    out = _ask(image, prompt, MEAL_SCHEMA)
    items = []
    for it in out.get("items") or []:
        if not isinstance(it, dict):
            continue
        grams = _num(it.get("grams"))
        name = str(it.get("name") or "").strip()
        if grams <= 0 or not name:
            continue
        items.append({
            "name": name,
            "name_he": str(it.get("name_he") or "").strip() or name,
            "grams": round(min(grams, 2000)),  # 2 kg of one food on one plate: a typo
            **_clean_per100(it),
        })
    return items


def read_label(image: bytes) -> dict:
    """Photo of a nutrition label -> per-100 g values + a confidence flag."""
    out = _ask(image, LABEL_PROMPT, LABEL_SCHEMA)
    if not out.get("is_label"):
        raise FoodAIError("That doesn't look like a nutrition label. Photograph the nutrition table.")
    serving = _num(out.get("serving_g"))
    raw = {k: _num(out.get(k)) for k in ("kcal", "protein", "carbs", "fat")}
    if not out.get("per_100g_visible", True):
        # Only per-serving numbers were readable: scale to 100 g ourselves
        # (simple arithmetic is safer done here than by the model).
        if serving <= 0:
            raise FoodAIError("Couldn't read the label: no per-100 g column and no serving size. Try a sharper photo.")
        raw = {k: v * 100 / serving for k, v in raw.items()}
    if all(v == 0 for v in raw.values()):
        raise FoodAIError("Couldn't read the label — try a sharper photo.")

    vals = _clean_per100(raw)
    # Sanity check: kcal should be close to 4·protein + 4·carbs + 9·fat.
    # A big gap means a misread digit (or kJ read as kcal), so I double-check it.
    expected = 4 * vals["protein"] + 4 * vals["carbs"] + 9 * vals["fat"]
    off = abs(vals["kcal"] - expected)
    confident = off <= max(25, 0.15 * max(vals["kcal"], expected))
    if not out.get("per_100g_visible", True):
        confident = False  # converted numbers: worth a look
    return {
        **vals,
        "serving_g": round(serving, 1) if serving > 0 else None,
        "name_guess": str(out.get("name_guess") or "").strip(),
        "confidence": "high" if confident else "low",
    }


def ean_ok(code: str) -> bool:
    """True if `code` is 8, 12 or 13 digits with a correct GS1 check digit.

    The GS1 rule (EAN-8, UPC-A, EAN-13): from the right, skipping the check
    digit, weights go 3,1,3,1,...; the check digit makes the sum a multiple of 10.
    A misread digit almost always breaks it, so this catches AI misreads.
    """
    if not re.fullmatch(r"\d{8}|\d{12}|\d{13}", code or ""):
        return False
    digits = [int(c) for c in code]
    body, check = digits[:-1], digits[-1]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def read_barcode(image: bytes) -> str | None:
    """Photo of a barcode -> its digits, or None if unreadable / checksum fails."""
    out = _ask(image, BARCODE_PROMPT, BARCODE_SCHEMA)
    digits = re.sub(r"\D", "", str(out.get("digits") or ""))
    return digits if ean_ok(digits) else None


def _my_foods_text(my_foods: list[dict]) -> str:
    """His foods as compact lines for the prompt: "12 | שיבולת שועל (oats) | usual 80 g"."""
    lines = []
    for f in my_foods:
        name = f["name"] + (f" ({f['name_en']})" if f.get("name_en") else "") + (f" [{f['brand']}]" if f.get("brand") else "")
        usual = f" | usual {round(f['serving_g'])} g" if f.get("serving_g") else ""
        lines.append(f"{f['id']} | {name}{usual}")
    return "\n".join(lines) or "(none yet)"


def parse_spoken_meal(audio: bytes | None = None, text: str | None = None,
                      my_foods: list[dict] | None = None) -> dict:
    """A spoken recording (or typed text) of what I ate -> {transcript, items}.

    Gemini hears the audio itself (no separate speech-to-text step: one call, and it copes
    with Hebrew/English mixed in one sentence). It gets my own foods so "my usual oats"
    lands on the oats I always log; my_food_id is checked against that list by the caller.
    Macros are per 100 g, like analyze_meal."""
    text = (text or "").strip()
    if not audio and not text:
        raise FoodAIError("Say or type what you ate first.")
    prompt = SPOKEN_PROMPT + "\n\nHIS FOODS (id | name | usual amount):\n" + _my_foods_text(my_foods or [])
    parts = [{"text": prompt}]
    if audio:
        parts.append(_inline(audio, _audio_mime_type(audio)))
    if text:
        parts.append({"text": f"What he said (typed): {text[:1000]}"})
    out = _ask_parts(parts, SPOKEN_SCHEMA)
    items = []
    for it in out.get("items") or []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        grams = _num(it.get("grams"))
        if not name or grams <= 0:
            continue
        items.append({
            "name": name,
            "name_he": str(it.get("name_he") or "").strip() or name,
            "my_food_id": int(_num(it.get("my_food_id"))) or None,
            "amount_said": bool(it.get("amount_said")),
            "grams": round(min(grams, 2000)),
            **_clean_per100(it),
        })
    meal = str(out.get("meal") or "").strip().lower()
    return {"transcript": str(out.get("transcript") or text).strip(),
            "meal": meal if meal in ("breakfast", "lunch", "dinner", "snack") else None,
            "items": items}
