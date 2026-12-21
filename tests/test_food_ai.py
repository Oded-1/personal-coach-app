"""Tests for app/food_ai.py. Gemini is never called: httpx.MockTransport plays it."""

import json

import httpx
import pytest

from app import food_ai
from app.food_ai import FoodAIError

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 20  # enough of a JPEG header for the mime check


def gemini_reply(answer) -> httpx.Response:
    """What a successful generateContent response looks like (answer = the JSON we asked for)."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})


@pytest.fixture
def fake_gemini(monkeypatch):
    """Route every request to a list of canned responses; record what was sent."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("FOOD_AI_MODEL", raising=False)
    monkeypatch.setattr(food_ai, "RETRY_PAUSE_S", 0)
    state = {"responses": [], "requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        r = state["responses"].pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(food_ai, "_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return state


# ---------- request shape ----------

def test_request_uses_header_key_schema_and_model(fake_gemini, monkeypatch):
    monkeypatch.setenv("FOOD_AI_MODEL", "gemini-test")
    fake_gemini["responses"] = [gemini_reply({"items": []})]
    food_ai.analyze_meal(JPEG, hint="2 pitas")
    req = fake_gemini["requests"][0]
    assert req.headers["x-goog-api-key"] == "test-key"
    assert "key=" not in str(req.url)          # never in the URL
    assert "/models/gemini-test:generateContent" in str(req.url)
    body = json.loads(req.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"] == food_ai.MEAL_SCHEMA
    assert body["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "image/jpeg"
    assert "2 pitas" in body["contents"][0]["parts"][1]["text"]


def test_default_model(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"items": []})]
    food_ai.analyze_meal(JPEG)
    assert "gemini-flash-lite-latest" in str(fake_gemini["requests"][0].url)


@pytest.mark.parametrize("head,mime", [
    (b"\xff\xd8\xff\xdb", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
    (b"\x00\x00\x00\x18ftypheic", "image/heic"),
])
def test_mime_type(head, mime):
    assert food_ai._mime_type(head + b"\x00" * 8) == mime


def test_unknown_image_type():
    with pytest.raises(FoodAIError, match="isn't a photo"):
        food_ai._mime_type(b"GIF89a....")


# ---------- analyze_meal ----------

def test_analyze_meal_parses_and_cleans(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"items": [
        {"name": "Chicken breast", "name_he": "חזה עוף, צלוי", "grams": 150.4,
         "kcal": 165, "protein": 31, "carbs": 0, "fat": 3.6},
        {"name": "Ghost", "name_he": "", "grams": 0, "kcal": 100, "protein": 1, "carbs": 1, "fat": 1},
        {"name": "Oil", "name_he": "", "grams": 10, "kcal": 3000, "protein": -5, "carbs": 0, "fat": 120},
        {"name": "Weird", "name_he": "משהו", "grams": 50, "kcal": 0, "protein": 80, "carbs": 80, "fat": 40},
    ]})]
    items = food_ai.analyze_meal(JPEG)
    assert [i["name"] for i in items] == ["Chicken breast", "Oil", "Weird"]  # 0 g dropped
    chicken, oil, weird = items
    assert chicken == {"name": "Chicken breast", "name_he": "חזה עוף, צלוי", "grams": 150,
                       "kcal": 165, "protein": 31, "carbs": 0, "fat": 3.6}
    assert oil["kcal"] == 900 and oil["protein"] == 0 and oil["fat"] == 100
    assert oil["name_he"] == "Oil"  # missing Hebrew name falls back to English
    # macros over 100 g/100 g are scaled down keeping their ratio; kcal computed when 0
    assert weird["protein"] + weird["carbs"] + weird["fat"] == pytest.approx(100, abs=0.2)
    assert weird["protein"] == weird["carbs"] == 40 and weird["fat"] == 20
    assert weird["kcal"] == pytest.approx(4 * 40 + 4 * 40 + 9 * 20)


def test_analyze_meal_empty_plate(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"items": []})]
    assert food_ai.analyze_meal(JPEG) == []


# ---------- read_label ----------

def label(**kw):
    base = {"is_label": True, "per_100g_visible": True, "kcal": 0, "protein": 0,
            "carbs": 0, "fat": 0, "serving_g": 0, "name_guess": ""}
    return gemini_reply({**base, **kw})


def test_read_label_per_100g(fake_gemini):
    # Cottage 5%: 4*11 + 4*1.5 + 9*5 = 95 kcal: consistent
    fake_gemini["responses"] = [label(kcal=97, protein=11, carbs=1.5, fat=5,
                                      serving_g=250, name_guess="קוטג' 5%")]
    out = food_ai.read_label(JPEG)
    assert out == {"kcal": 97, "protein": 11, "carbs": 1.5, "fat": 5,
                   "serving_g": 250, "name_guess": "קוטג' 5%", "confidence": "high"}


def test_read_label_converts_per_serving(fake_gemini):
    # Only a 30 g serving visible: 120 kcal, 3 p, 18 c, 4 f -> x100/30
    fake_gemini["responses"] = [label(per_100g_visible=False, kcal=120, protein=3,
                                      carbs=18, fat=4, serving_g=30)]
    out = food_ai.read_label(JPEG)
    assert out["kcal"] == 400 and out["protein"] == 10 and out["carbs"] == 60
    assert out["fat"] == pytest.approx(13.3)
    assert out["serving_g"] == 30
    assert out["confidence"] == "low"  # converted numbers always get a second look


def test_read_label_per_serving_without_size(fake_gemini):
    fake_gemini["responses"] = [label(per_100g_visible=False, kcal=120, protein=3)]
    with pytest.raises(FoodAIError, match="serving size"):
        food_ai.read_label(JPEG)


def test_read_label_inconsistent_kcal_is_low_confidence(fake_gemini):
    # kJ read as kcal: 1650 "kcal" for 10 p / 60 c / 13 f (~397 kcal) -> clamped + flagged
    fake_gemini["responses"] = [label(kcal=1650, protein=10, carbs=60, fat=13)]
    out = food_ai.read_label(JPEG)
    assert out["kcal"] == 900
    assert out["confidence"] == "low"
    assert out["serving_g"] is None


def test_read_label_not_a_label(fake_gemini):
    fake_gemini["responses"] = [label(is_label=False)]
    with pytest.raises(FoodAIError, match="nutrition label"):
        food_ai.read_label(JPEG)


def test_read_label_all_zero(fake_gemini):
    fake_gemini["responses"] = [label()]
    with pytest.raises(FoodAIError, match="sharper photo"):
        food_ai.read_label(JPEG)


# ---------- barcodes ----------

@pytest.mark.parametrize("code,ok", [
    ("7290000066318", True),    # EAN-13 (Israeli 729 prefix)
    ("4006381333931", True),    # EAN-13
    ("7290000066319", False),   # wrong check digit
    ("96385074", True),         # EAN-8
    ("036000291452", True),     # UPC-A
    ("12345", False),
    ("", False),
    ("72900000663ab", False),
])
def test_ean_ok(code, ok):
    assert food_ai.ean_ok(code) is ok


def test_read_barcode(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"digits": "7 290000 066318"})]
    assert food_ai.read_barcode(JPEG) == "7290000066318"  # spaces stripped


def test_read_barcode_bad_checksum_is_none(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"digits": "7290000066319"})]
    assert food_ai.read_barcode(JPEG) is None


def test_read_barcode_unreadable(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"digits": ""})]
    assert food_ai.read_barcode(JPEG) is None


# ---------- errors ----------

def test_no_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(FoodAIError, match="No GEMINI_API_KEY"):
        food_ai.analyze_meal(JPEG)


def test_quota_429(fake_gemini):
    fake_gemini["responses"] = [httpx.Response(429, json={"error": {}})]
    with pytest.raises(FoodAIError, match="quota"):
        food_ai.analyze_meal(JPEG)
    assert len(fake_gemini["requests"]) == 1  # 429 is not retried


def test_503_retried_then_success(fake_gemini):
    fake_gemini["responses"] = [httpx.Response(503), gemini_reply({"digits": "96385074"})]
    assert food_ai.read_barcode(JPEG) == "96385074"
    assert len(fake_gemini["requests"]) == 2


def test_503_twice_is_busy(fake_gemini):
    fake_gemini["responses"] = [httpx.Response(503), httpx.Response(500)]
    with pytest.raises(FoodAIError, match="busy"):
        food_ai.analyze_meal(JPEG)


def test_timeout(fake_gemini):
    fake_gemini["responses"] = [httpx.ReadTimeout("slow")]
    with pytest.raises(FoodAIError, match="too long"):
        food_ai.analyze_meal(JPEG)


def test_network_down(fake_gemini):
    fake_gemini["responses"] = [httpx.ConnectError("no route")]
    with pytest.raises(FoodAIError, match="reach Gemini"):
        food_ai.analyze_meal(JPEG)


def test_bad_key(fake_gemini):
    fake_gemini["responses"] = [httpx.Response(403)]
    with pytest.raises(FoodAIError, match="API key"):
        food_ai.analyze_meal(JPEG)


def test_bad_json(fake_gemini):
    fake_gemini["responses"] = [gemini_reply('{"items": [{"name": "cut off')]
    with pytest.raises(FoodAIError, match="didn't make sense"):
        food_ai.analyze_meal(JPEG)


def test_blocked_answer_without_content(fake_gemini):
    fake_gemini["responses"] = [httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]})]
    with pytest.raises(FoodAIError, match="didn't make sense"):
        food_ai.analyze_meal(JPEG)


# ---------- spoken meals ----------

M4A = b"\x00\x00\x00\x1cftypM4A " + b"\x00" * 20


@pytest.mark.parametrize("head,mime", [
    (M4A, "audio/m4a"), (b"\x1a\x45\xdf\xa3" + b"\x00" * 8, "audio/webm"), (b"OggS" + b"\x00" * 8, "audio/ogg"),
    (b"RIFF\x00\x00\x00\x00WAVE", "audio/wav"), (b"ID3\x04" + b"\x00" * 8, "audio/mp3")])
def test_audio_mime_type(head, mime):
    assert food_ai._audio_mime_type(head) == mime


def test_audio_mime_type_rejects_junk():
    with pytest.raises(FoodAIError, match="recording"):
        food_ai._audio_mime_type(b"hello there!")


def test_parse_spoken_meal_sends_audio_my_foods_and_cleans(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"transcript": "my oats and two eggs", "meal": "Breakfast", "items": [
        {"name": "oats", "name_he": "שיבולת שועל", "my_food_id": 12, "amount_said": False, "grams": 80,
         "kcal": 380, "protein": 13, "carbs": 60, "fat": 7},
        {"name": "eggs", "name_he": "ביצה", "my_food_id": 0, "amount_said": True, "grams": 110,
         "kcal": 155, "protein": 13, "carbs": 1, "fat": 11},
        {"name": "", "name_he": "", "my_food_id": 0, "amount_said": True, "grams": 50,
         "kcal": 1, "protein": 1, "carbs": 1, "fat": 1}]})]
    out = food_ai.parse_spoken_meal(audio=M4A, my_foods=[{"id": 12, "name": "שיבולת שועל", "name_en": "oats",
                                                          "serving_g": 80}])
    assert out["transcript"] == "my oats and two eggs" and out["meal"] == "breakfast"
    assert [(i["name"], i["my_food_id"], i["amount_said"]) for i in out["items"]] == [
        ("oats", 12, False), ("eggs", None, True)]
    body = json.loads(fake_gemini["requests"][0].content)
    parts = body["contents"][0]["parts"]
    assert "12 | שיבולת שועל (oats) | usual 80 g" in parts[0]["text"]
    assert parts[1]["inline_data"]["mime_type"] == "audio/m4a"
    assert body["generationConfig"]["responseSchema"] == food_ai.SPOKEN_SCHEMA


def test_parse_spoken_meal_typed_text(fake_gemini):
    fake_gemini["responses"] = [gemini_reply({"transcript": "", "items": []})]
    out = food_ai.parse_spoken_meal(text="two eggs")
    assert out == {"transcript": "two eggs", "meal": None, "items": []}
    parts = json.loads(fake_gemini["requests"][0].content)["contents"][0]["parts"]
    assert len(parts) == 2 and "two eggs" in parts[1]["text"] and "(none yet)" in parts[0]["text"]
    with pytest.raises(FoodAIError, match="first"):
        food_ai.parse_spoken_meal()
