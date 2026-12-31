"""Food search: what I type → the foods I most likely mean, the plain ones first.

No AI: it runs on every keystroke, so it has to be instant and free. Three steps:

1. **Words.** Each word I typed is compared with every word in the food list. "eggs" finds "egg",
   "schnitzel" finds "shnitzel" (SAME), "omel" finds "omelet" (still typing), and only when nothing
   fits, "chiken" finds "chicken" (a typo).
2. **Foods.** A food has to have all my words. Only when no food does, the ones that miss one count too.
3. **Order.** Foods I log come first. Then the food that IS the thing I typed ("Milk, whole") before
   foods that only contain it ("Cheese, cow milk"), and short plain names before special versions
   (powder, candied, a brand, "fried in soy oil").

The word list is kept in memory per database; a food I add joins it right away.
"""

import re
import sqlite3
import threading
from collections import OrderedDict
from functools import lru_cache

from app import usda
from app.fooddb import _BRANDS, _CHAINS, _NEGATIONS, food_out, tokens

# Different spellings and names for the same thing. Every word in a row finds the others.
SAME = [
    "schnitzel shnitzel schnitzels", "hummus humus houmous hommus", "omelette omelet", "yogurt yoghurt yogurts",
    "falafel felafel", "shawarma shwarma shawerma", "tahini tahina techina", "eggplant aubergine", "zucchini courgette squash",
    "cilantro coriander", "shrimp prawn", "bolognese bolognaise bolognaisse", "ground minced mince", "ketchup catsup",
    "hamburger burger", "oatmeal oats oat porridge", "chickpea garbanzo", "cola coke", "burekas bourekas borek", "couscous kuskus",
    "labneh labaneh labane", "challah halla hallah", "doughnut donut", "chili chilli", "fries chips", "tortilla wrap",
    "fillet filet", "steak entrecote", "beet beetroot", "arugula rocket", "bun roll", "scrambled scramble", "soda pop",
    "toast toasted", "pasta spaghetti", "בולונז בולונזה", "קוטג קוטג׳", "ציפס טוגנים", "קורנפלקס דגני", "יוגורט יוגורטים", "המבורגר בורגר", "שווארמה שוורמה", "פתיתים אפטיטים",
]
# A looser "also try": a bolognese is written as "meat sauce" in the American list.
ALSO = {"bolognese": ["meat"], "bolognaise": ["meat"], "latte": ["coffee"], "cutlet": ["schnitzel", "patties"],
        "mash": ["mashed"], "fry": ["fried"], "roast": ["roasted", "baked"], "roasted": ["baked"], "grilled": ["broiled"],
        "boiled": ["cooked", "poached"], "shake": ["drink", "powder"], "stake": ["steak"], "avo": ["avocado"], "pb": ["peanut"]}

# Little words that say nothing about the food. "Homemade" helps the order, but isn't needed.
FILLER = {"with", "and", "of", "in", "the", "a", "an", "my", "some", "on", "or", "for", "to", "עם", "של", "או", "עוד"}
HOME = {"homemade", "home", "recipe", "made", "ביתי", "ביתית", "ביתיים", "ביתיות"}

# First words that are only a drawer: in "Fish, tuna, canned" the food is tuna.
DRAWERS = {"fish", "cheese", "cereal", "cereals", "seeds", "nuts", "fruit", "bread", "beef", "meat", "spices", "drink", "candy",
           "nutritional", "דג", "גבינת", "גבינה", "בשר", "לחם", "דגני"}

# Words that cost nothing: this is what people mean when they don't say.
PLAIN = {"raw", "whole", "plain", "cooked", "fresh", "regular", "white", "medium", "natural", "unflavored", "boiled", "poached",
         "baked", "roasted", "broiled", "grilled", "brewed", "skin", "eaten", "not", "without", "boneless", "s", "no", "added", "fat", "cow",
         "טרי", "טריה", "טריים", "מבושל", "מבושלת", "מבושלים", "לבן", "רגיל", "רגילה", "עץ", "פרה", "שומן", "שלם", "שלמה", "קלוי", "אפוי", "אפויה"}

# Special versions nobody means unless they say so.
SPECIAL = {"powder", "powdered", "dried", "dry", "dehydrated", "candied", "flour", "flakes", "bran", "medical", "mix", "unprepared",
           "substitute", "imitation", "diet", "frozen", "meal", "instant", "canned", "infant", "chips", "nectar", "extract", "skins",
           "reduced", "sweetened", "protein-free", "syrup", "creamer", "whitener", "concentrate", "glazed", "coated", "mufleta", "matza",
           "matzo", "peel", "fruit", "meatless", "vegetarian", "dairy", "human", "camel", "buffalo", "goat", "sheep", "אם", "גמל", "בופאלו", "עזים", "כבשים", "sugar", "סוכר", "קליפה", "קליפות", "stuffed", "dessert", "decaffeinated", "evaporated", "condensed", "commercial", "prepackaged",
           "אבקה", "אבקת", "מיובש", "מיובשת", "מיובשים", "מסוכר", "קמח", "סובין", "רפואי", "תמי", "מצה", "משומר", "קפוא", "ממותק"}
UNCOOKED = {"raw", "uncooked", "dry"}
# Raw or dry is what's in the pack, not on the plate, for these.
EATEN_COOKED = {"chicken", "beef", "turkey", "rice", "pasta", "noodles", "spaghetti", "fish", "salmon", "potato", "potatoe", "lentil",
                "meat", "ground", "patties", "עוף", "בקר", "אורז", "פסטה", "אטריות", "הודו", "דג", "סלמון", "בשר", "אדמה", "עדשים"}
FATS = re.compile(r"^(oil|margarine|butter|drippings|canola|soy|sunflower|corn|ב?שמן|ב?מרגרינה|ב?חמאה|קנולה|סויה|חמניות|תירס)$")

WITHOUT = _NEGATIONS | {"בלי", "no", "not", "without", "free", "low"}

HEBREW = re.compile(r"[\u0590-\u05ff]")


@lru_cache(maxsize=50_000)
def stem(word: str) -> str:
    """The part that stays the same: eggs → egg, berries → berry, חביתות / חביתה → חבית."""
    if HEBREW.search(word):
        cut = re.sub(r"(יות|ות|ים|יה|ה|ת)$", "", word)
        return cut if len(cut) >= 3 else word
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and re.search(r"(sh|ch|x|ss|to)es$", word):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")) else word


_SAME = {stem(w): {stem(x) for x in row.split()} for row in SAME for w in row.split()}


def typo(a: str, b: str) -> bool:
    """One slip apart (a letter wrong, missing, extra, or two swapped); two for words of 8+ letters."""
    allowed = 2 if min(len(a), len(b)) >= 8 else 1
    if abs(len(a) - len(b)) > allowed or a[0] != b[0]:
        return False
    before, row = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, before, row = row, row if before is None else before, [i]
        for j, cb in enumerate(b, 1):
            cost = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, before[j - 2] + 1)
            row.append(cost)
        before = prev
        if min(row) > allowed:
            return False
    return row[-1] <= allowed


class _Name:
    """One name of one food, cut into words."""
    __slots__ = ("food_id", "words", "raw", "head", "core", "first", "drawer", "also", "source", "minus", "special")

    def __init__(self, food_id: int, text: str, brand: str | None, source: str, also: str = ""):
        words = [w for w in tokens(text) if w != "ffq"]
        self.food_id, self.source = food_id, source
        self.words = tuple(stem(w) for w in words)
        self.raw = frozenset(words) if HEBREW.search(text) else None
        # What the food is, before the details: "Milk" in "Milk, whole", "tuna" in "Fish, tuna, canned".
        parts = [p for p in ([stem(w) for w in tokens(p)] for p in re.split(r"[,(]|\bwith\b|\bor\b", text.replace("FFQ-", ""))) if p]
        what = next((p for p in parts if not set(p) <= _DRAWERS | _ANIMAL), parts[0] if parts else [])
        self.head = frozenset(what) | frozenset(parts[0] if parts else ())
        # In English the last word is the real food: a "banana pudding" is a pudding.
        self.core = what[-1] if what and not HEBREW.search(text) else None
        self.first = what[0] if what else None
        self.drawer = frozenset(parts[0]) if parts and what is not parts[0] else frozenset()
        self.special = frozenset(w for i, w in enumerate(self.words) if w in _SPECIAL and (i == 0 or words[i - 1] not in WITHOUT))
        self.also = frozenset(stem(w) for w in tokens(also) + tokens(brand)) - set(self.words)
        self.minus = 0.0
        if brand or _BRANDS & set(words) or re.search(r",\s*[A-Z][a-z]+(/|$)", text) and source == "tzameret":
            self.minus += 0.10                            # one company's product
        if _CHAINS & set(words) or re.search(r"fast food|restaurant", text):
            self.minus += 0.12
        if "FFQ" in text:
            self.minus += 0.12                            # a survey average of several foods


_PLAIN, _SPECIAL, _COOKED = ({stem(w) for w in s} for s in (PLAIN, SPECIAL, EATEN_COOKED))
_UNCOOKED = {stem(w) for w in UNCOOKED}
_DRAWERS = {stem(w) for w in DRAWERS}
_ANIMAL = {"cow", "sheep", "goat", "milk"}              # "Cheese, cow milk, cottage" isn't milk


class Index:
    def __init__(self):
        self.names: list[_Name] = []
        self.by_word: dict[str, set[int]] = {}
        self.count = self.last_id = 0

    def add(self, rows: list[sqlite3.Row]) -> None:
        other = usda.also_known_as()
        for r in rows:
            also = other.get(r["source_ref"], "") if r["source"] == "usda" else ""
            for text in dict.fromkeys(t for t in (r["name"], r["name_en"]) if t):
                n = _Name(r["id"], text, r["brand"], r["source"], also)
                for w in {*n.words, *n.also}:
                    self.by_word.setdefault(w, set()).add(len(self.names))
                self.names.append(n)
            self.count, self.last_id = self.count + 1, max(self.last_id, r["id"])

    def words_like(self, raw: str, alone: bool = False) -> dict[str, float]:
        """Every word in the list that could be the one I typed → how sure (1 = the same word)."""
        w, out = stem(raw), {}
        for x in _SAME.get(w, ()):
            out[x] = 0.97
        for x in ALSO.get(raw, ()):
            out[stem(x)] = 0.75 if x != "meat" or not alone else 0
        for v in self.by_word:
            if v == w or v == raw:
                out[v] = 1.0
            elif len(raw) >= 2 and v.startswith(raw):
                out[v] = max(out.get(v, 0), 0.72)                       # still typing
            elif len(raw) >= 3 and raw in v:
                # Hebrew glues "in", "the", "and" to the word; in English it's just another word.
                out[v] = max(out.get(v, 0), 0.62 if HEBREW.search(raw) and len(v) - len(raw) <= 2 else 0.35)
        if len(w) >= 4 and max(out.values(), default=0) < 0.7:
            for v in self.by_word:
                if len(v) >= 4 and typo(w, v):
                    out[v] = max(out.get(v, 0), 0.66)
        return {v: s for v, s in out.items() if s and v in self.by_word}

    def find(self, typed: list[str]) -> list[tuple[float, float, int]]:
        """(score, how much of what I typed is the food itself: 0 to 1, food id), each food once."""
        need = [w for w in typed if w not in FILLER and w not in HOME] or typed
        home = {stem(w) for w in HOME} if HOME & set(typed) else set()
        likes = [self.words_like(w, alone=len(need) == 1) for w in need]
        hits = [set().union(*(self.by_word[v] for v in like)) if like else set() for like in likes]
        found = set.intersection(*hits)
        if not found and len(need) > 1:                                  # nothing has them all: one may be missing
            count: dict[int, int] = {}
            for h in hits:
                for i in h:
                    count[i] = count.get(i, 0) + 1
            found = {i for i, n in count.items() if n >= max(1, len(need) - 1)}
        best: dict[int, tuple[float, float]] = {}
        for i in found:
            n = self.names[i]
            score = self._score(n, likes, set(need), home)
            if score > best.get(n.food_id, (-9, 0)):
                best[n.food_id] = score
        return [(s, is_it, f) for f, (s, is_it) in best.items()]

    def _score(self, n: _Name, likes: list[dict[str, float]], typed: set[str], home: set[str]) -> tuple[float, float]:
        used, sure, in_head = set(), 0.0, 0.0
        for like in likes:
            top, which = 0.0, None
            for v in n.words:
                if (q := like.get(v, 0)) > top:
                    top, which = q, v
            for v in n.also:
                if (q := like.get(v, 0) * 0.85) > top:
                    top, which = q, None
            sure += top
            if which:
                used.add(which)
                if which in n.head:
                    in_head += top
        sure, in_head = sure / len(likes), in_head / len(likes)
        said = {stem(w) for w in typed}
        words = set(n.words)
        extra = words - used - said
        score = 2 * sure + 0.45 * in_head - n.minus
        whole_drawer = bool(n.drawer & used)                              # "bread" means any "Bread, rye"
        # The food itself: nothing in the first part of the name but what I typed ("Milk, whole").
        if whole_drawer or n.head and n.head <= used | _DRAWERS | _PLAIN:
            score += 0.25
        score -= 0.035 * len([w for w in extra if w not in _PLAIN and w not in FILLER and not w.isdigit()]) + 0.006 * len(extra)
        score -= 0.2 * min(2, len(n.special - used - said))
        if any(FATS.match(w) for w in extra):
            score -= 0.08
        if extra & _UNCOOKED and words & _COOKED or any(
                w in _NEGATIONS and i + 1 < len(n.words) and n.words[i + 1] in used for i, w in enumerate(n.words)):
            score -= 0.18
        if not whole_drawer and n.core and n.core not in used | _PLAIN | _DRAWERS:
            score -= 0.2
        if whole_drawer or n.first in used:
            score += 0.08
        if n.raw and typed and all(HEBREW.search(w) for w in typed):
            score -= 0.3 * len(typed - n.raw) / len(typed)              # חלב is milk, חלבה is halva
        if "bolognese" in typed or "bolognaise" in typed:                    # it's the tomato kind
            score += 0.15 if "tomato" in words else 0
        if home and words & home:
            score += 0.5
        return score, in_head


# --- one index per database ------------------------------------------------------------------------

_KEEP = 3                 # databases kept in memory (~10 MB each; the server has 1 GB)
_indexes: OrderedDict[str, Index] = OrderedDict()
_lock = threading.Lock()  # one search at a time: they take milliseconds, and a new food changes the index


def _index(conn: sqlite3.Connection) -> Index:
    """The index of this database. New foods are added to it; anything else means a fresh one.
    (Foods are never renamed in the app. After importing Tzameret again, restart it.)"""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    index = _indexes.pop(path, None) or Index()
    columns = "SELECT id, name, name_en, brand, source, source_ref FROM foods"
    count, last = conn.execute("SELECT COUNT(*), MAX(id) FROM foods").fetchone()
    if (count, last or 0) != (index.count, index.last_id):
        new = conn.execute(f"{columns} WHERE id > ?", (index.last_id,)).fetchall()
        if index.count + len(new) != count:
            index, new = Index(), conn.execute(columns).fetchall()
        index.add(new)
    if path:
        _indexes[path] = index
        while len(_indexes) > _KEEP:
            _indexes.popitem(last=False)
    return index


def search(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict]:
    typed = tokens(q)
    if not typed:
        return []
    with _lock:
        found = _index(conn).find(typed)
    if not found:
        return []
    uses = {r[0]: r[1] for r in conn.execute("SELECT food_id, COUNT(*) FROM food_entries WHERE food_id IS NOT NULL GROUP BY food_id")}
    mine = {r[0] for r in conn.execute("SELECT id FROM foods WHERE source NOT IN ('tzameret', 'usda')")}
    # Something I ate before beats everything that fits about as well. But "milk" is milk, not the
    # cottage cheese ("cow milk") I log every day, so it counts for less when it only contains the word.
    ranked = sorted(((s + ((0.15 + 0.45 * is_it) * (1 + 0.03 * min(uses[f], 20)) if f in uses else 0.1 if f in mine else 0), f)
                     for s, is_it, f in found), key=lambda x: (-x[0], x[1]))[:limit]
    marks = ",".join("?" * len(ranked))
    rows = {r["id"]: r for r in conn.execute(f"SELECT * FROM foods WHERE id IN ({marks})", [f for _, f in ranked])}
    return [food_out(rows[f]) for _, f in ranked]
