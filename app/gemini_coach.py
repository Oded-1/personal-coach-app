"""The coach on Gemini, for the app with accounts (the beta).

Same job as coach.run_claude: task + snapshot + answer format in, a dict in that format out.
Everything after it (checking the plan, the preview, Apply) is shared.

GEMINI_API_KEY in .env is one key for everybody, so each person has a monthly limit
(usage.check_limit). It has to be a PAID key: on Google's free one, people at Google may read
what's sent, and this is health data.
"""

import json
import os

import httpx

from app import usage

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Tried with made-up people (31 Dec 2026): Flash-Lite that thinks longer wrote plans as sensible as
# 3.8 Flash's, in 10 seconds instead of 2 minutes, for about 1 cent instead of 3.
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_THINKING = "high"
RETRY_STATUS = {500, 502, 503, 504}


def model() -> str:
    return os.getenv("COACH_GEMINI_MODEL") or DEFAULT_MODEL


def thinking() -> str:
    return os.getenv("COACH_GEMINI_THINKING") or DEFAULT_THINKING


def paid() -> bool:
    """Whether the key is a paid one. Only the owner knows, so it's a line in .env. Until it's
    there, the app tells everybody that Google may read what's sent."""
    return (os.getenv("GEMINI_PAID") or "").lower() in ("1", "true", "yes")


def available() -> dict:
    if not os.getenv("GEMINI_API_KEY"):
        return {"ready": False, "problem": "The coach isn't connected yet. The owner of the app has to add its key."}
    return {"ready": True, "problem": None}


def for_gemini(node):
    """Our JSON Schema with only the keywords Gemini knows. Titles and defaults only cost tokens."""
    if isinstance(node, dict):
        return {k: ({name: for_gemini(s) for name, s in v.items()} if k == "properties" else for_gemini(v))
                for k, v in node.items() if k not in ("title", "default")}
    if isinstance(node, list):
        return [for_gemini(x) for x in node]
    return node


def _client() -> httpx.Client:
    """One place to build it, so tests can swap in a fake."""
    return httpx.Client()


def run(rules: str, task: str, snapshot: dict, schema: dict, timeout: int) -> dict:
    from app.coach import CoachError                         # here, because coach.py imports this file
    if not available()["ready"]:
        raise CoachError(available()["problem"])
    data = json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False, default=str)
    body = {
        "systemInstruction": {"parts": [{"text": rules}]},
        "contents": [{"role": "user", "parts": [{"text": f"{task}\n\n## Data snapshot\n\n```json\n{data}\n```\n"}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": for_gemini(schema),
                             "thinkingConfig": {"thinkingLevel": thinking()}},
    }
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}        # a header, never the URL: URLs get logged
    name = model()
    with _client() as http:
        for attempt in (1, 2):
            try:
                r = http.post(API_URL.format(model=name), json=body, headers=headers, timeout=timeout)
            except httpx.TimeoutException:
                raise CoachError("The coach took too long to answer. Try again.") from None
            except httpx.HTTPError:
                raise CoachError("Couldn't reach the coach. Check the internet and try again.") from None
            if r.status_code not in RETRY_STATUS or attempt == 2:
                break
    if r.status_code == 429:
        raise CoachError("The coach has had too many questions for now. Try again in a few minutes.")
    if r.status_code in RETRY_STATUS:
        raise CoachError("The coach is busy right now. Try again in a minute.")
    if r.status_code != 200:
        print(f"Gemini coach: HTTP {r.status_code}: {r.text[:300]}")       # for the owner's log; no answers in it
        raise CoachError(f"The coach isn't working right now (code {r.status_code}). Tell the owner of the app.")
    try:
        reply = r.json()
    except ValueError:
        raise CoachError("The coach's answer didn't arrive in one piece. Try again.") from None
    usage.record_gemini((snapshot.get("review") or {}).get("kind", "other"), name, reply)
    try:
        parts = reply["candidates"][0]["content"]["parts"]
        out = json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
    except (KeyError, IndexError, TypeError, ValueError):
        raise CoachError("The coach's answer didn't make sense. Try again.") from None
    if not isinstance(out, dict):
        raise CoachError("The coach's answer didn't make sense. Try again.")
    return out
