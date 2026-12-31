# Food tracking (milestone 10): spec

The one rule: **logging a meal must be fast.** Most meals repeat, so a repeat is one tap.
Photos are for new meals. Every number on screen is either from a food database
(per 100 g × grams) or was read off a label, never an AI's free guess of total kcal
(see the Round A benchmark: AI is OK at naming food, bad at portion size).

## Data sources, in lookup order
1. **My foods** (`foods` table, source `custom` / `label` / `off` / `tzameret` / `usda`): anything used once is here.
2. **Tzameret**: Israel's national nutrient database (Ministry of Health, data.gov.il dataset
   `nutrition-database`). ~4,600 foods per 100 g, Hebrew names, plus unit weights
   ("1 medium pita = 90 g"). Imported once into SQLite by `python -m app.fooddb import-tzameret`.
   Resources: foods `c3cb0630-0650-46c1-a068-82d575c094b2` (fields: `smlmitzrach` code,
   `shmmitzrach` Hebrew name, `english_name` if present, `food_energy` kcal, `protein`,
   `carbohydrates`, `total_fat`), unit names `98fb46fe-e8de-4067-94d2-b0a8ea4269da`
   (`smlmida`, `shmmida`), unit weights `755d28c0-75f7-40e1-9c8c-ecdd106f9b2d`
   (`mmitzrach` food code, `mida` unit code, `mishkal` grams). Read via the CKAN datastore API
   (`/api/3/action/datastore_search?resource_id=…&limit=…&offset=…`).
   **USDA** (source `usda`): ~5,200 everyday foods with English names and amounts ("1 cup"), from the food list of the
   US diet survey (FNDDS 2021-2023, public domain). Trimmed copy in the repo (`app/usda_foods.json.gz`), put into the
   database by itself (`app/usda.py`). Photo and voice matching don't use it: they were tuned on Tzameret.
   **Search** (`app/food_search.py`): typos, other spellings (schnitzel = shnitzel) and plurals; the plain food first.
   Compare before and after a change with `uv run python -m bench.food_search`.
3. **Open Food Facts** (barcodes): `https://world.openfoodfacts.org/api/v2/product/{code}.json?fields=product_name,product_name_he,brands,nutriments,serving_quantity`.
   Good coverage of Israeli `729…` barcodes (Osem, Tnuva, Strauss checked). Send a
   `User-Agent: coach-app/1.0 (personal)` header. A hit is saved into `foods` (source `off`), so the next scan is instant and offline.
4. **Not found** → label photo → Gemini reads per-100 g values → I check them, type a name
   → saved to `foods` (source `label`, with the barcode) → logged.

AI: **Gemini Flash-Lite** (`gemini-flash-lite-latest`, free tier), key `GEMINI_API_KEY` in `.env`.
Images are resized in the browser (long side 1280 px, JPEG ~0.8) before upload: faster.

## Tables (in app/db.py SCHEMA)
```sql
CREATE TABLE IF NOT EXISTS foods (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,          -- shown name (Hebrew or English, as typed/imported)
    name_en     TEXT,                   -- English name when known (search matches both)
    brand       TEXT,
    barcode     TEXT UNIQUE,            -- EAN/UPC digits, NULL for generic foods
    source      TEXT NOT NULL,          -- tzameret / usda / off / label / custom
    source_ref  TEXT,                   -- tzameret code / OFF code
    kcal        REAL NOT NULL,          -- all per 100 g
    protein     REAL NOT NULL,
    carbs       REAL NOT NULL,
    fat         REAL NOT NULL,
    serving_g   REAL,                   -- default portion (label serving, OFF serving, or last used)
    units       TEXT,                   -- JSON [{"name": "יחידה בינונית", "grams": 90}, ...] (Tzameret)
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS food_entries (
    id          INTEGER PRIMARY KEY,
    date        TEXT NOT NULL,          -- YYYY-MM-DD, local
    meal        TEXT NOT NULL,          -- breakfast / lunch / dinner / snack
    food_id     INTEGER,                -- NULL for quick-add or AI items with no DB match
    name        TEXT NOT NULL,          -- copied at log time (history survives food edits)
    grams       REAL,                   -- NULL for quick-add (kcal/protein only)
    kcal        REAL NOT NULL,          -- absolute values for this entry, not per 100 g
    protein     REAL NOT NULL,
    carbs       REAL NOT NULL DEFAULT 0,
    fat         REAL NOT NULL DEFAULT 0,
    source      TEXT NOT NULL,          -- recent / search / photo / voice / barcode / label / quick / copy
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_food_entries_date ON food_entries(date);
```
Search: an FTS5 virtual table over `foods(name, name_en, brand)` if simple, otherwise `LIKE`.
Ranking: my foods used most often first, then exact/prefix matches, then the rest.

**Meal default by time of logging:** before 11:00 breakfast, 11–16 lunch, 16–21 dinner, else snack. Always changeable.

**Targets:** kcal 2800, protein 150 g (kv keys `food_target_kcal`, `food_target_protein`, defaults if unset).

## API (all JSON unless noted; errors are `{"error": "..."}` with 4xx like the rest of the app)

| Method + path | Body / params | Returns |
|---|---|---|
| `GET /food` | | static/food.html |
| `GET /api/food/day?date=` | default today | `{date, entries:[Entry], totals:{kcal,protein,carbs,fat}, targets:{kcal,protein}, by_meal:{breakfast:[ids]…}}` |
| `POST /api/food/entries` | `{entries:[NewEntry]}` (one or many) | `{created:[Entry], day:<same as GET day for that date>}` |
| `PATCH /api/food/entries/{id}` | any of `{grams, meal, name, kcal, protein, carbs, fat, date}`; if the entry has `food_id` and `grams` changes, macros are recomputed from the food | `{entry, day}` |
| `DELETE /api/food/entries/{id}` | | `{day}` |
| `POST /api/food/copy` | `{entry_ids:[..], to_date, meal?}` (meal omitted = keep each entry's meal) | `{created:[Entry], day}` |
| `GET /api/food/search?q=&limit=20` | | `[Food]` |
| `GET /api/food/foods/{id}` | | `Food` |
| `POST /api/food/foods` | `{name, barcode?, brand?, kcal, protein, carbs, fat, serving_g?, source:"label"\|"custom"}` (per 100 g) | `Food` (409 if barcode exists → returns that food in `food`) |
| `GET /api/food/barcode/{code}?off=false` | digits only; `off=false` = my foods only | `{found:true, food:Food, from:"mine"\|"off"}` or `{found:false, code}` |
| `POST /api/food/barcode/{code}/off` | OFF's `product` object (or `null`), fetched by the phone | same as above; a hit is saved |
| `POST /api/food/label` | raw image body (`Content-Type: image/jpeg`) | `{kcal, protein, carbs, fat, serving_g, name_guess, per:"100g", confidence}` (not saved) |
| `POST /api/food/photo?hint=` | raw image body | `{items:[PhotoItem], seconds}` |
| `POST /api/food/barcode-photo` | raw image body | `{code}` or 404: fallback when live scanning fails |
| `POST /api/food/voice` | raw audio body (m4a/webm/…), or JSON `{text}` | `{transcript, meal|null, items:[PhotoItem], seconds}` |
| `GET /api/food/health?quick=` | | `{boot, database:{ok,message}, ai:{ok,message}}`; `quick=true` = only `boot` (a new id per app start) |
| `POST /api/restart` | header `X-Coach-App: 1` | `{ok, boot}`; 409 while the coach is working, or when not run by systemd |
| `GET /api/food/history?days=28` | | `{days:[{date, kcal, protein, entries}], avg7:{kcal, protein, days_logged}, targets}` |

Shapes:
- `Entry` = `{id, date, meal, food_id, name, grams, kcal, protein, carbs, fat, source, created_at}`
- `NewEntry` = `{date?, meal?, food_id?, name?, grams?, kcal?, protein?, carbs?, fat?, source}`:
  with `food_id` + `grams` the server computes macros (and fills name); without `food_id`, `name` + `kcal` + `protein` are required.
- `Food` = `{id, name, name_en, brand, barcode, source, kcal, protein, carbs, fat, serving_g, units:[{name, grams}]}` (per 100 g)
- `PhotoItem` = `{name, name_he, grams, food_id|null, matched_name|null, kcal, protein, carbs, fat (per 100 g), source:"db"|"ai"}`:
  the server tries to match each AI item to a food (`name_he` against Tzameret/my foods); a confident match → `source:"db"` with that food's per-100 g; otherwise the AI's per-100 g estimate, `source:"ai"`.
  Voice items can also be `source:"mine"`: Gemini got my foods (`fooddb.my_foods`: anything logged, plus saved label/custom/barcode foods, most-logged first) and picked one by id; the server checks the id is really in that list. No amount said → the food's usual grams (`serving_g`, the last amount logged). Shared logic: `fooddb.resolve_items`.

Raw-image endpoints read `await request.body()` (no python-multipart dependency), cap 8 MB.

## Module ownership (who writes what)
- `app/food.py`: entries, day/history/copy, targets, coach summary. `app/fooddb.py`: foods table, search, Tzameret import CLI, Open Food Facts lookup. Routes in `app/main.py`. Tests `tests/test_food.py`.
- `app/food_ai.py`: Gemini calls only. Functions (sync, raise `FoodAIError` with a human message):
  - `analyze_meal(image: bytes, hint: str | None = None) -> list[dict]`: items `{name, name_he, grams, kcal, protein, carbs, fat}` (per 100 g estimates)
  - `read_label(image: bytes) -> dict`: `{kcal, protein, carbs, fat, serving_g, name_guess, confidence}` per 100 g (Israeli labels always show per 100 g; convert if only per serving is visible)
  - `read_barcode(image: bytes) -> str | None`: digits printed under the barcode
  - Tests `tests/test_food_ai.py` (HTTP mocked, never call Gemini in tests).
- `static/food.html`, `static/food.js`, `static/food.css`: the Food tab.
- `static/scanner.js` + `static/vendor/`: live barcode scanner (zxing-wasm, served locally) exposing
  `window.Scanner.open({onCode, onCancel})`: a full-screen camera sheet that calls `onCode("7290000066318")`.
- `static/index.html`, `static/app.js`, `static/common.js`: tab bar (Food replaces Week, with a fork-and-knife icon),
  Today nutrition bars, a Week link on Today.

## UI (Food tab)
Top → bottom:
1. Header "Food", date line with ‹ › to change day (defaults today).
2. **Totals card:** two bars, kcal `1,940 / 2,800` and protein `118 / 150 g`, carbs/fat as small text.
3. **Action row** (big round icon buttons, one row): 🎤 Voice · 📷 Photo · ▦ Barcode · 🔍 Search · ⧉ Copy · ＋ Calories. Nothing logged yet = a card that explains them, with "Copy from yesterday" when there's something to copy. With accounts, Search opens with the foods this person eats most.
4. **Today's entries** grouped by meal; each row: name, grams, kcal, protein. Tap a row → edit sheet (grams stepper ±10 / ±50, meal, delete). Each row has a small picture on the left, picked from the name (`static/food-icons.js`: first matching word rule wins, no match = a plate). **Swipe the list sideways** to change day. **Hold a row** (it sinks in, then pops) → "Copy to today" (same meal, grams and numbers, with Undo) or "Select more" → tick others → "Copy N to today".
5. **Last 7 days:** small bar chart of kcal vs target + protein, with 7-day averages.

Sheets (bottom sheets, one at a time):
- **Search:** input autofocus, results as you type (debounced 150 ms), tap → grams sheet (units chips from Tzameret like "1 medium (90 g)", serving chip, number field) → Add.
- **Voice (Dec 2026):** tap → recording starts (MediaRecorder: iPhone AAC/m4a, Chrome WebM), tap the mic again to send (max 60 s), or type / use the keyboard's dictation. Gemini hears the audio directly (one call, copes with Hebrew + English mixed) and gets my foods, so "my usual oats" lands on my oats. Review = the photo review sheet without Oil, with "Fix what I heard" + Redo (re-parses the edited text). Meal from the sentence ("for lunch…") if said, else by the clock.
- **Photo:** file input **without** `capture`, so iOS offers Photo Library as well as the camera (photos are often added hours later). The EXIF capture time (read in the browser before resizing, which drops EXIF) sets the meal, and the day when it's within the last week: "Taken Yesterday 13:42 · logs to Yesterday" with a "Log to Today" button. Then resize → "Reading your plate…" → item list, each with grams stepper, source badge (DB/AI), tap name to swap via search, remove ×; optional "Oil? none / a little / a lot" (+0 / +5 / +15 g olive oil) → "Log N items".
- **Scan:** live camera → code → `/api/food/barcode/{code}` → found: grams sheet → Add. Not found: "New product" flow → take label photo → fields prefilled (editable) + name input (required) → Save & log.
- **Copy:** day chips (Yesterday, then the 6 days before), entries of that day with checkboxes grouped by meal, "Select all" per meal, "Copy N to <day>".
- **Messages you can tap:** when a food landed on another day than the one you see, the message says so ("Copied Oats to today · Go to today ›"). Tapping it opens that day and lights the food up; Undo is next to it (`toast(text, kind, {label, run})` in `static/common.js`).
- **Quick add:** name (optional), kcal, protein.

Style: follow the existing app (iOS-like cards, `style.css` variables, dark mode, `reveal` fade-ins, `icon()` helper, `api()` helper, toasts). Mobile first (iPhone, home-screen PWA), thumb-reachable buttons, no layout jumps.
