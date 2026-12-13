"""Food-photo benchmark: which vision model estimates meals best?

Round A uses Nutrition5k (Google research: cafeteria dishes weighed ingredient
by ingredient, so the kcal/protein "truth" is real, not guessed).
Round B (later) will use the same runner on your own weighed meals.

Every model gets the SAME prompt and must answer in the SAME JSON shape
(items with grams + macros, plus totals), so the only thing that differs is
the model. Results are cached per (model, dish, run) in results.jsonl, so a
crash or rate limit never re-spends calls that already succeeded.

Usage:
  uv run python -m bench.food_photo run   --model claude:haiku [--runs 1] [--limit 40]
  uv run python -m bench.food_photo run   --model gemini:gemini-2.5-flash
  uv run python -m bench.food_photo score
"""

import argparse
import base64
import json
import os
import statistics as st
import subprocess
import time
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "bench" / "n5k"
RESULTS = DATA / "results.jsonl"
WORKDIR = ROOT / "data" / "bench" / "workdir"  # empty folder: claude -p loads no CLAUDE.md

PROMPT = """You are a nutrition estimator. Look at this photo of a single meal
(seen from directly above, on a standard dinner plate ~27 cm wide).
List every food you can see, estimate each one's weight in grams as served,
and its kcal, protein, carbs and fat. Include likely hidden fats
(oil, butter, dressing) as their own item if the food looks cooked in or
dressed with them. Then give totals. Answer only with the JSON."""

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "grams": {"type": "number"},
                    "kcal": {"type": "number"},
                    "protein": {"type": "number"},
                    "carbs": {"type": "number"},
                    "fat": {"type": "number"},
                },
                "required": ["name", "grams", "kcal", "protein", "carbs", "fat"],
            },
        },
        "total_grams": {"type": "number"},
        "total_kcal": {"type": "number"},
        "total_protein": {"type": "number"},
        "total_carbs": {"type": "number"},
        "total_fat": {"type": "number"},
    },
    "required": ["items", "total_grams", "total_kcal", "total_protein", "total_carbs", "total_fat"],
}


# ---------- model adapters: image path -> parsed JSON dict ----------

def ask_claude(model: str, img: Path) -> dict:
    """claude -p on the Pro plan. The image goes in as a stream-json content
    block (no Read tool round trip = fewer tokens)."""
    WORKDIR.mkdir(parents=True, exist_ok=True)
    msg = {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.b64encode(img.read_bytes()).decode()}},
        {"type": "text", "text": PROMPT},
    ]}}
    cmd = [str(Path.home() / ".local/bin/claude"), "-p",
           "--model", model,
           "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--json-schema", json.dumps(SCHEMA),
           "--system-prompt", "You estimate food nutrition from photos.",
           "--tools", "", "--strict-mcp-config", "--setting-sources", "",
           "--no-session-persistence", "--max-turns", "3"]
    p = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True,
                       text=True, cwd=WORKDIR, timeout=180)
    # stream-json input requires stream-json output; the last "result" event has the answer
    results = [json.loads(l) for l in p.stdout.splitlines() if '"type":"result"' in l]
    if not results:
        raise RuntimeError((p.stderr or p.stdout)[:300])
    out = results[-1]
    if out.get("is_error") or "structured_output" not in out:
        raise RuntimeError(str(out)[:300])
    return out["structured_output"]


def ask_gemini(model: str, img: Path) -> dict:
    """Gemini REST API, free tier key from AI Studio. responseSchema forces the JSON shape."""
    body = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": "image/jpeg",
                             "data": base64.b64encode(img.read_bytes()).decode()}},
            {"text": PROMPT},
        ]}],
        "generationConfig": {"responseMimeType": "application/json",
                             "responseSchema": SCHEMA, "temperature": 0.2},
    }
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": os.environ["GEMINI_API_KEY"]})  # header, never in the URL
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.load(r)
    return json.loads(out["candidates"][0]["content"]["parts"][0]["text"])


ADAPTERS = {"claude": ask_claude, "gemini": ask_gemini}


# ---------- run ----------

def done_keys() -> set:
    if not RESULTS.exists():
        return set()
    return {(r["model"], r["dish"], r["run"]) for r in map(json.loads, RESULTS.open()) if "answer" in r}


def run(model_id: str, runs: int, limit: int, pause: float) -> None:
    provider, model = model_id.split(":", 1)
    truth = json.loads((DATA / "truth.json").read_text())[:limit]
    done = done_keys()
    for run_no in range(runs):
        for d in truth:
            key = (model_id, d["id"], run_no)
            if key in done:
                continue
            t0 = time.time()
            rec = {"model": model_id, "dish": d["id"], "run": run_no}
            try:
                rec["answer"] = ADAPTERS[provider](model, DATA / "img" / f"{d['id']}.jpg")
            except Exception as e:  # keep going; failures are counted in the score
                rec["error"] = f"{type(e).__name__}: {e}"[:300]
            rec["seconds"] = round(time.time() - t0, 1)
            with RESULTS.open("a") as f:
                f.write(json.dumps(rec) + "\n")
            got = rec.get("answer", {}).get("total_kcal", "ERR")
            print(f"{model_id} run{run_no} {d['id']}: {got} kcal (truth {d['kcal']:.0f}) {rec['seconds']}s", flush=True)
            time.sleep(pause)


# ---------- score ----------

def pct_err(est: float, true: float) -> float:
    return (est - true) / true * 100


def score() -> None:
    truth = {d["id"]: d for d in json.loads((DATA / "truth.json").read_text())}
    recs = [json.loads(l) for l in RESULTS.open()]
    models = sorted({r["model"] for r in recs})
    # Fair comparison: only dishes that EVERY model answered (run 0).
    answered = [{r["dish"] for r in recs if r["model"] == m and "answer" in r and r["run"] == 0} for m in models]
    common = set.intersection(*answered) if answered else set()
    print(f"Scored on {len(common)} dishes every model answered. MAE = mean absolute % error, "
          f"med = median, bias = mean signed error (+ over, - under), spread = same photo asked 3x.")
    print(f"{'model':32} {'n':>3} {'kcal MAE%':>9} {'kcal med%':>9} {'kcal bias%':>10} {'prot MAE%':>9} "
          f"{'prot bias%':>10} {'grams MAE%':>10} {'within20%':>9} {'sec':>5} {'fail':>4} {'spread%':>7}")
    for m in models:
        ok = [r for r in recs if r["model"] == m and "answer" in r and r["run"] == 0 and r["dish"] in common]
        fails = sum(1 for r in recs if r["model"] == m and "error" in r)
        if not ok:
            print(f"{m:32} no answers, {fails} failures")
            continue
        ek = [pct_err(r["answer"]["total_kcal"], truth[r["dish"]]["kcal"]) for r in ok]
        ep = [pct_err(r["answer"]["total_protein"], truth[r["dish"]]["protein"]) for r in ok
              if truth[r["dish"]]["protein"] >= 5]  # % error on ~0 g protein is meaningless
        eg = [pct_err(r["answer"]["total_grams"], truth[r["dish"]]["mass"]) for r in ok]
        within = sum(abs(e) <= 20 for e in ek) / len(ek) * 100
        # consistency: same dish asked again, how far apart are the kcal answers?
        spreads = []
        for dish in {r["dish"] for r in recs if r["model"] == m and r["run"] > 0}:
            ks = [r["answer"]["total_kcal"] for r in recs
                  if r["model"] == m and r["dish"] == dish and "answer" in r]
            if len(ks) >= 2:
                spreads.append((max(ks) - min(ks)) / st.mean(ks) * 100)
        spread = f"{st.median(spreads):.0f}" if spreads else "-"
        print(f"{m:32} {len(ok):>3} {st.mean(map(abs, ek)):>9.0f} {st.median(map(abs, ek)):>9.0f} {st.mean(ek):>+10.0f} "
              f"{st.mean(map(abs, ep)):>9.0f} {st.mean(ep):>+10.0f} {st.mean(map(abs, eg)):>10.0f} "
              f"{within:>8.0f}% {st.median(r['seconds'] for r in ok):>5.1f} {fails:>4} {spread:>7}")


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--model", required=True, help="provider:model, e.g. claude:haiku")
    r.add_argument("--runs", type=int, default=1)
    r.add_argument("--limit", type=int, default=40)
    r.add_argument("--pause", type=float, default=0.0, help="seconds between calls (free-tier rate limits)")
    sub.add_parser("score")
    a = ap.parse_args()
    run(a.model, a.runs, a.limit, a.pause) if a.cmd == "run" else score()
