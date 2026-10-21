"""Generate the SYNTHETIC lost-and-found dataset (v1). Everything here is invented: no real students, no real reports.

Run from the project root (standard library only):
    python research/datasets/lost_found/scripts/generate_synthetic.py            write synthetic_v1/reports.csv + MANIFEST.json
    python research/datasets/lost_found/scripts/generate_synthetic.py --check    regenerate in memory and compare with the files

Same seed + same script = byte-identical output (that is what "reproducible" means).

HOW IT WORKS (plain language)
1. A catalogue lists item types (calculator, bottle, ...) with colours, brands, distinguishing marks and synonyms.
2. For each type we make several "confusable sets": a colour + brand combination, e.g. "black Casio calculators".
3. Inside a set we create 2 to 3 sibling objects (item groups) that differ only by a distinguishing mark. They are the
   "difficult negatives": nearly identical, but not the same object.
4. Each object gets a lost report and usually a found report written with DIFFERENT words (synonyms, other templates,
   sometimes with details missing). Some objects have no counterpart at all (distractors).
5. LEAKAGE CONTROL: whole confusable sets are assigned to train / validation / test (60/20/20), so every object and its
   difficult negatives stay together in one split. The wording templates are also divided between the splits, so
   the test set uses sentence patterns the train set never uses.
"""
import hashlib
import json
import random
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema import COLUMNS, DATASET_DIR, LOCATIONS, read_rows, write_rows  # noqa: E402
from validate import measure  # noqa: E402

GENERATOR_VERSION = "1.0"
DATASET_VERSION = "synthetic_v1.0"
SEED = 42
OUT_DIR = DATASET_DIR / "synthetic_v1"
SETS_PER_TYPE = 3
SPLIT_SHARE = (("train", 0.6), ("validation", 0.2), ("test", 0.2))
BASE_DATE = date(2026, 8, 1)

# ---------------------------------------------------------------------------------------------------------------
# Catalogue. category must be an app category. lost/found: different everyday words for the same object.
# ---------------------------------------------------------------------------------------------------------------
CATALOGUE = [
    {"key": "calculator", "category": "Electronics", "lost": ["scientific calculator", "calculator", "Casio calculator"],
     "found": ["calculator", "scientific calculator", "calc"], "colors": ["black", "grey", "blue", "white"],
     "brands": ["Casio fx-991", "Casio fx-82", "Citizen", "Texas Instruments"],
     "marks": ["a sticker on the back", "a scratch across the screen", "the name written inside the cover", "a cracked corner", "a rubber band around it"]},
    {"key": "earphones", "category": "Electronics", "lost": ["earphones", "wired earphones", "earbuds"],
     "found": ["headset", "earphones with a wire", "earbuds"], "colors": ["white", "black", "red", "blue"],
     "brands": ["boAt", "JBL", "Realme", "Sony"],
     "marks": ["a cracked left earbud", "tangled wire", "a small pouch", "a tape mark on the cable", "one missing ear tip"]},
    {"key": "powerbank", "category": "Electronics", "lost": ["power bank", "powerbank"],
     "found": ["portable charger", "power bank", "portable battery"], "colors": ["black", "white", "blue", "silver"],
     "brands": ["Mi 10000mAh", "Ambrane", "Realme 20000mAh", "Anker"],
     "marks": ["a scratched corner", "a sticker on top", "a short cable attached", "a dent on one side", "a green LED that blinks"]},
    {"key": "pendrive", "category": "Electronics", "lost": ["pen drive", "USB pendrive"],
     "found": ["USB flash drive", "pen drive", "memory stick"], "colors": ["black", "red", "silver", "blue"],
     "brands": ["SanDisk 32GB", "HP 16GB", "Kingston 64GB", "Sony 8GB"],
     "marks": ["a keyring hole", "a missing cap", "a label with initials", "a chipped edge"]},
    {"key": "charger", "category": "Electronics", "lost": ["laptop charger", "charger"],
     "found": ["power adapter", "laptop charger", "charger cable"], "colors": ["black", "white", "grey"],
     "brands": ["Dell", "HP", "Lenovo", "Asus"],
     "marks": ["tape around the wire", "a long cable", "a name sticker on the adapter", "a bent pin"]},
    {"key": "phone", "category": "Electronics", "lost": ["mobile phone", "phone"],
     "found": ["smartphone", "mobile", "phone"], "colors": ["black", "blue", "white", "green"],
     "brands": ["Redmi", "Samsung", "Realme", "Poco"],
     "marks": ["a cracked screen", "a transparent cover", "a cartoon wallpaper", "a sticker on the back", "a ring holder"]},
    {"key": "headphones", "category": "Electronics", "lost": ["headphones", "over-ear headphones"],
     "found": ["headset", "headphones", "over-ear headset"], "colors": ["black", "white", "red", "grey"],
     "brands": ["Sony", "JBL", "boAt Rockerz", "Zebronics"],
     "marks": ["a torn ear cushion", "a scratch on the band", "a sticker on one cup", "a loose hinge"]},
    {"key": "idcard", "category": "ID / Cards", "lost": ["college ID card", "ID card"],
     "found": ["student identity card", "ID card", "college card"], "colors": ["blue", "white", "green", "yellow"],
     "brands": ["CSE", "ECE", "Mechanical", "Civil"],
     "marks": ["a lanyard", "a plastic cover", "a faded photo", "a punched hole at the top"]},
    {"key": "librarycard", "category": "ID / Cards", "lost": ["library card", "library membership card"],
     "found": ["library card", "membership card", "card from the library"], "colors": ["green", "orange", "white"],
     "brands": ["Central Library", "Department Library", "Reading Room"],
     "marks": ["a rubber band", "a folded corner", "a name stamp", "a barcode scratch"]},
    {"key": "buspass", "category": "ID / Cards", "lost": ["bus pass", "bus card"],
     "found": ["transport pass", "bus pass", "travel card"], "colors": ["yellow", "pink", "blue"],
     "brands": ["Route 12", "Route 7", "Route 21", "Express line"],
     "marks": ["a laminated cover", "a corner cut off", "a photo stuck on", "a pen mark on the back"]},
    {"key": "notebook", "category": "Books / Notes", "lost": ["notebook", "DSA notebook", "class notes"],
     "found": ["copybook", "notes register", "notebook"], "colors": ["red", "blue", "green", "black"],
     "brands": ["Classmate", "Navneet", "spiral bound", "hardbound"],
     "marks": ["a name on the first page", "formulas on the last page", "coloured stickers", "a coffee stain", "a torn corner"]},
    {"key": "textbook", "category": "Books / Notes", "lost": ["textbook", "engineering book"],
     "found": ["book", "textbook", "reference book"], "colors": ["blue cover", "red cover", "yellow cover", "green cover"],
     "brands": ["Engineering Mathematics", "Data Structures", "Physics", "Python Programming"],
     "marks": ["a name inside", "highlighted pages", "a bookmark inside", "a cracked spine", "a library stamp"]},
    {"key": "backpack", "category": "Bags / Wallets", "lost": ["backpack", "bag"],
     "found": ["rucksack", "backpack", "bag"], "colors": ["black", "navy", "grey", "green"],
     "brands": ["Wildcraft", "Skybags", "American Tourister", "Puma"],
     "marks": ["a keychain on the zip", "a torn side pocket", "a bottle holder", "a patch on the front", "a broken zip puller"]},
    {"key": "wallet", "category": "Bags / Wallets", "lost": ["wallet", "leather wallet"],
     "found": ["purse", "wallet", "leather wallet"], "colors": ["brown", "black", "tan", "blue"],
     "brands": ["Wildhorn", "Hidesign", "Fastrack", "plain leather"],
     "marks": ["a worn corner", "a photo inside", "torn stitching", "a coin pocket"]},
    {"key": "pencilcase", "category": "Bags / Wallets", "lost": ["pencil pouch", "pencil case"],
     "found": ["pouch", "pencil case", "stationery pouch"], "colors": ["pink", "blue", "black", "green"],
     "brands": ["Camlin", "Faber-Castell", "canvas", "plastic"],
     "marks": ["a zip with a tag", "ink stains", "a name label", "a cartoon print"]},
    {"key": "keys", "category": "Keys", "lost": ["bunch of keys", "room keys"],
     "found": ["key bunch", "keys on a ring", "keys"], "colors": ["silver", "golden", "mixed"],
     "brands": ["Yale", "Godrej", "Dorset", "Link"],
     "marks": ["a red keychain", "a tiny football keychain", "a bottle opener", "a plastic tag", "a bike key", "three keys on the ring"]},
    {"key": "bikekey", "category": "Keys", "lost": ["bike key", "motorcycle key"],
     "found": ["key with a remote", "bike key", "vehicle key"], "colors": ["black", "blue", "red"],
     "brands": ["Honda", "Hero", "Bajaj", "TVS"],
     "marks": ["a leather keychain", "a missing rubber cap", "a name tag", "a sticker on the remote"]},
    {"key": "glasses", "category": "Clothing / Accessories", "lost": ["spectacles", "glasses"],
     "found": ["eyeglasses", "specs", "glasses"], "colors": ["black", "brown", "transparent", "silver"],
     "brands": ["round frame", "rectangular frame", "thin metal frame", "thick frame"],
     "marks": ["a blue case", "one arm taped", "a scratched lens", "a missing nose pad", "a cleaning cloth inside"]},
    {"key": "watch", "category": "Clothing / Accessories", "lost": ["wrist watch", "watch"],
     "found": ["wristwatch", "digital watch", "watch"], "colors": ["black", "silver", "golden", "brown"],
     "brands": ["Casio", "Fastrack", "Titan", "Noise"],
     "marks": ["a scratched glass", "a leather strap", "a metal strap", "a loose buckle", "a cracked bezel"]},
    {"key": "hoodie", "category": "Clothing / Accessories", "lost": ["hoodie", "sweatshirt"],
     "found": ["jacket", "hoodie", "zip-up"], "colors": ["grey", "black", "navy", "maroon"],
     "brands": ["Nike", "H&M", "Roadster", "plain"],
     "marks": ["an ink stain on the pocket", "a missing drawstring", "a small tear on the sleeve", "a printed logo"]},
    {"key": "waterbottle", "category": "Water bottles / Lunch boxes", "lost": ["water bottle", "steel bottle"],
     "found": ["steel flask", "water bottle", "bottle"], "colors": ["silver", "black", "blue", "green"],
     "brands": ["Milton", "Cello", "boAt", "Borosil"],
     "marks": ["a dent near the bottom", "a cat sticker on the lid", "a name scratched on it", "a rubber grip", "a loose cap"]},
    {"key": "lunchbox", "category": "Water bottles / Lunch boxes", "lost": ["lunch box", "tiffin"],
     "found": ["tiffin box", "lunch box", "food container"], "colors": ["blue", "green", "pink", "orange"],
     "brands": ["Milton", "Cello", "Tupperware", "Signoraware"],
     "marks": ["a cracked lid", "a spoon attached", "a name sticker", "a rubber strap", "three containers"]},
    {"key": "umbrella", "category": "Other", "lost": ["umbrella", "folding umbrella"],
     "found": ["umbrella", "black umbrella", "rain umbrella"], "colors": ["black", "red", "navy", "green"],
     "brands": ["Fastrack", "plain", "printed", "automatic"],
     "marks": ["a broken handle", "a wooden handle", "a name tag", "one bent rib", "a loose strap"]},
    {"key": "helmet", "category": "Other", "lost": ["helmet", "bike helmet"],
     "found": ["motorcycle helmet", "helmet", "riding helmet"], "colors": ["black", "red", "white", "grey"],
     "brands": ["Studds", "Vega", "Steelbird", "Axor"],
     "marks": ["a scratched visor", "a sticker on the side", "a name on the strap", "a cracked vent"]},
    {"key": "labcoat", "category": "Other", "lost": ["lab coat", "white lab coat"],
     "found": ["white apron", "lab coat", "lab apron"], "colors": ["white"],
     "brands": ["size M", "size L", "size S", "size XL"],
     "marks": ["a name embroidered on it", "an ink stain on the pocket", "a missing button", "a torn hem"]},
]

# ---------------------------------------------------------------------------------------------------------------
# Wording templates. Each id belongs to exactly ONE split (see TEMPLATE_SPLIT): the test set never reuses train wording.
# Placeholders: {noun} {color} {brand} {mark} {Mark} {loc} {when}
# ---------------------------------------------------------------------------------------------------------------
# Optional pieces ({brand_c}, {mark_sent}, ...) are filled in or left empty by build_pieces(), so a missing brand or
# mark never leaves broken punctuation behind.
LOST_COMPLETE = {
    "L1": "Lost my {color} {brand_s}{noun} near the {loc}.{mark_sent} Please contact me if found.",
    "L2": "I think I left my {noun} ({color}{brand_c}) at the {loc}.{mark_dd}",
    "L3": "Missing: {color} {noun}{brand_c}. Last seen around the {loc}{mark_semi}.",
    "L4": "{brand_s}{noun} in {color} went missing {when} at the {loc}.{mark_recog}",
    "L5": "Can't find my {noun}! Colour {color}{brand_c}.{mark_sent} Probably lost somewhere near the {loc} {when}.",
    "L6": "Looking for {a_c} {color} {noun}{brand_p} that I lost at the {loc}.{mark_special}",
    "L7": "Lost {when}: {noun}. Colour {color}{brand_make}.{mark_Mark} Last place I remember is the {loc}.",
    "L8": "My {color} {noun} went missing.{brand_sent} Check the {loc} if you are around.{mark_sent}",
}
FOUND_COMPLETE = {
    "F1": "Found {a_c} {color} {noun} at the {loc}.{brand_sent}{mark_sent} Please verify before claiming.",
    "F2": "Someone left {an} {noun} in the {loc} {when}. Looks {color}{brand_c}.{mark_sent}",
    "F3": "Picked up {a_c} {color} {noun} near the {loc}.{brand_seems}{mark_sent}",
    "F4": "{noun} ({color}{brand_c}) found {when} around the {loc}.{mark_sent} Owner can message me.",
    "F5": "Handed in at the {loc}: {an} {noun}, {color}{brand_c}.{mark_sent}",
    "F6": "Anyone missing their {noun}? Found it {when} at the {loc}. {Color}{brand_c}.{mark_sent}",
    "F7": "Found {when}: {color} {noun}{brand_by}. Lying near the {loc}.{mark_sent}",
    "F8": "Left on a bench at the {loc}: {an} {noun}. Colour {color}{brand_c}.{mark_sent}",
}
SHORT = {
    "SL1": "{color} {noun} lost", "SL2": "lost my {noun}, {color}", "SL3": "{noun} missing near {loc}", "SL4": "need my {color} {noun} back",
    "SF1": "{color} {noun} found", "SF2": "found {an} {noun}, {color}", "SF3": "{noun} left at {loc}", "SF4": "anyone missing {color} {noun}?",
}
NO_ATTRIBUTES = {
    "NL1": "Lost my {noun} around the {loc}. Please contact me if found.",
    "NL2": "I can't find my {noun}. I was at the {loc} {when}.",
    "NL3": "My {noun} went missing {when}. Last at the {loc}.",
    "NL4": "Please help me find my {noun}, lost near the {loc}.",
    "NF1": "Someone left {an} {noun} at the {loc}. Nobody has come to claim.",
    "NF2": "Found {an} {noun} {when}. Message me to claim.",
    "NF3": "Spotted {an} {noun} lying near the {loc}.",
    "NF4": "Picked up {an} {noun} at the {loc}. Ask me for details.",
}
# Which split may use which template (about 4 : 2 : 2 for the 8 complete templates, 2 : 1 : 1 for the short ones).
TEMPLATE_SPLIT = {
    "train": {"L1", "L2", "L3", "L4", "F1", "F2", "F3", "F4", "SL1", "SL2", "SF1", "SF2", "NL1", "NL2", "NF1", "NF2"},
    "validation": {"L5", "L6", "F5", "F6", "SL3", "SF3", "NL3", "NF3"},
    "test": {"L7", "L8", "F7", "F8", "SL4", "SF4", "NL4", "NF4"},
}
WHEN = ["yesterday", "this morning", "on Monday", "last evening", "after class", "two days ago", "during lunch", "on Friday"]
NO_TEMPLATE = "NONE"
COMPLETENESS_WEIGHTS = (("complete", 0.65), ("short", 0.12), ("no_attributes", 0.13), ("no_description", 0.10))


def pick_weighted(rng: random.Random, weights) -> str:
    x, total = rng.random(), 0.0
    for value, w in weights:
        total += w
        if x < total:
            return value
    return weights[-1][0]


def typo(rng: random.Random, text: str) -> str:
    """Swap two neighbouring letters in one longer word (a very light, realistic typing slip)."""
    words = text.split(" ")
    candidates = [i for i, w in enumerate(words) if len(w) >= 6 and w.isalpha()]
    if not candidates:
        return text
    i = rng.choice(candidates)
    w = words[i]
    j = rng.randrange(1, len(w) - 2)
    words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
    return " ".join(words)


def cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


PLURAL_NOUN = re.compile(r"\b(earphones|earbuds|headphones|spectacles|glasses|specs|keys)\b")


def is_plural(noun: str) -> bool:
    return bool(PLURAL_NOUN.search(noun.lower()))


def article(word: str) -> str:
    """'a' or 'an' for the word that follows (a simple rule, good enough for our vocabulary)."""
    w = word.lower()
    if w.startswith(("usb", "uni", "use", "eu")):
        return "a"
    return "an" if w[:1] in "aeiou" else "a"


def build_pieces(*, noun: str, color: str, brand: str, mark: str, loc: str, when: str) -> dict:
    """Every placeholder a template may use. Optional pieces are '' when the detail is not stated."""
    return {
        "noun": noun, "color": color, "Color": cap(color), "loc": loc.lower(), "when": when, "brand": brand, "mark": mark,
        "an": "some" if is_plural(noun) else article(noun), "a_c": "some" if is_plural(noun) else article(color),
        "brand_s": f"{brand} " if brand else "", "brand_c": f", {brand}" if brand else "", "brand_ca": f", {article(brand)} {brand}" if brand else "",
        "brand_p": f" ({brand})" if brand else "", "brand_sent": f" {brand}." if brand else "", "brand_make": f", make {brand}" if brand else "",
        "brand_by": f" by {brand}" if brand else "", "brand_seems": f" Seems to be {brand}." if brand else "",
        "mark_sent": f" It has {mark}." if mark else "", "mark_dd": f" Distinguishing detail: {mark}." if mark else "",
        "mark_semi": f"; {mark}" if mark else "", "mark_recog": f" You can recognise it by {mark}." if mark else "",
        "mark_and": f" and has {mark}" if mark else "", "mark_special": f" Special mark: {mark}." if mark else "",
        "mark_Mark": f" {cap(mark)}." if mark else "", "mark_tail": f", it has {mark}" if mark else "",
    }


def render_report(rng, *, role, item, group, split, report_no, lost_date, found_offset) -> dict:
    """Write one report about one object, using the wording rules of its split."""
    kind = pick_weighted(rng, COMPLETENESS_WEIGHTS)
    prefix = "L" if role == "lost" else "F"
    pool = {"complete": LOST_COMPLETE if role == "lost" else FOUND_COMPLETE,
            "short": {k: v for k, v in SHORT.items() if k.startswith("S" + prefix)},
            "no_attributes": {k: v for k, v in NO_ATTRIBUTES.items() if k.startswith("N" + prefix)}}
    allowed = TEMPLATE_SPLIT[split]
    mention_mark = rng.random() < (0.85 if role == "lost" else 0.5)   # finders often keep identifying details to themselves
    mention_brand = rng.random() < 0.85
    noun = rng.choice(item["lost"] if role == "lost" else item["found"])
    when = rng.choice(WHEN)
    loc = group["lost_location"] if role == "lost" else group["found_location"]
    color = group["color"]
    brand = group["brand"] if mention_brand else ""
    mark = group["mark"] if mention_mark else ""

    if kind == "complete":
        tid = rng.choice(sorted(t for t in pool["complete"] if t in allowed))
        pieces = build_pieces(noun=noun, color=color, brand=brand, mark=mark, loc=loc, when=when)
        description = cap(" ".join(pool["complete"][tid].format(**pieces).split()))
        stated = {"color": color, "brand": brand, "marks": mark}
        title = cap(f"{color} {noun}") if role == "lost" else cap(f"{noun} ({color})")
    elif kind == "short":
        tid = rng.choice(sorted(t for t in pool["short"] if t in allowed))
        pieces = build_pieces(noun=noun, color=color, brand="", mark="", loc=loc, when=when)
        description = pool["short"][tid].format(**pieces)
        stated = {"color": color if "{color}" in pool["short"][tid] else "", "brand": "", "marks": ""}
        title = cap(noun)
    elif kind == "no_attributes":
        tid = rng.choice(sorted(t for t in pool["no_attributes"] if t in allowed))
        pieces = build_pieces(noun=noun, color="", brand="", mark="", loc=loc, when=when)
        description = pool["no_attributes"][tid].format(**pieces)
        stated = {"color": "", "brand": "", "marks": ""}
        title = cap(noun)
    else:  # no_description: only a title and the structured details
        tid = NO_TEMPLATE  # there is no wording at all, so nothing can leak
        description = ""
        title = cap(f"{color} {noun}") if role == "lost" else cap(noun)
        stated = {"color": color, "brand": brand, "marks": ""}
    if kind != "no_description" and rng.random() < 0.08:
        description = typo(rng, description)
    event_date = lost_date if role == "lost" else lost_date + timedelta(days=found_offset)
    return {
        "report_id": f"S{report_no:04d}", "role": role, "item_group_id": group["id"], "confusable_set": group["set"],
        "category": item["category"], "title": title, "description": description, "location": loc,
        "event_date": event_date.isoformat(), "color": stated["color"], "brand": stated["brand"], "marks": stated["marks"],
        "completeness": kind, "source": "synthetic_generated", "split": split, "template_id": tid,
    }


def build_rows() -> list[dict]:
    rng = random.Random(SEED)

    # 1) confusable sets: unique (type, colour, brand) combinations
    sets = []
    for item in CATALOGUE:
        combos = [(c, b) for c in item["colors"] for b in item["brands"]]
        rng.shuffle(combos)
        for color, brand in combos[:SETS_PER_TYPE]:
            sets.append({"item": item, "color": color, "brand": brand})
    rng.shuffle(sets)

    # 2) whole sets go to one split (60/20/20)
    n = len(sets)
    cut_train, cut_val = round(n * SPLIT_SHARE[0][1]), round(n * (SPLIT_SHARE[0][1] + SPLIT_SHARE[1][1]))
    for i, s in enumerate(sets):
        s["split"] = "train" if i < cut_train else "validation" if i < cut_val else "test"
    sets.sort(key=lambda s: (s["item"]["key"], s["color"], s["brand"]))
    for i, s in enumerate(sets, start=1):
        s["id"] = f"CS{i:03d}"

    # 3) objects inside each set, then reports
    rows: list[dict] = []
    group_no = 0
    report_no = 0
    for s in sets:
        item = s["item"]
        marks = rng.sample(item["marks"], k=rng.choice([2, 2, 3]))  # 2 or 3 look-alike siblings with different marks
        for mark in marks:
            group_no += 1
            lost_loc = rng.choice(LOCATIONS)
            found_loc = lost_loc if rng.random() < 0.6 else rng.choice(LOCATIONS)
            group = {"id": f"G{group_no:03d}", "set": s["id"], "color": s["color"], "brand": s["brand"], "mark": mark,
                     "lost_location": lost_loc, "found_location": found_loc}
            lost_date = BASE_DATE + timedelta(days=rng.randrange(0, 60))
            fate = pick_weighted(rng, (("matched", 0.75), ("lost_only", 0.12), ("found_only", 0.13)))
            plan = {"matched": ["lost"] + ["found"] * rng.choice([1, 1, 2]), "lost_only": ["lost"], "found_only": ["found"]}[fate]
            for role in plan:
                report_no += 1
                rows.append(render_report(rng, role=role, item=item, group=group, split=s["split"], report_no=report_no,
                                          lost_date=lost_date, found_offset=rng.randrange(0, 5)))
    rows.sort(key=lambda r: r["report_id"])
    return rows


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest_for(csv_path: Path, rows: list[dict]) -> dict:
    return {
        "dataset_version": DATASET_VERSION, "generator_version": GENERATOR_VERSION, "seed": SEED, "source": "synthetic_generated",
        "real_student_data": False, "sets_per_type": SETS_PER_TYPE, "split_share": dict(SPLIT_SHARE),
        "report_count": len(rows), "reports_csv_sha256": sha256_file(csv_path),
        "note": "All reports are invented. Results on this data do not show real-world performance.",
    }


def main(argv: list[str]) -> int:
    rows = build_rows()
    csv_path, manifest_path, stats_path = OUT_DIR / "reports.csv", OUT_DIR / "MANIFEST.json", OUT_DIR / "STATS.json"
    if "--check" in argv:
        tmp = OUT_DIR / "_check.csv"
        write_rows(tmp, rows)
        try:
            same_rows = csv_path.exists() and tmp.read_bytes() == csv_path.read_bytes()
            same_manifest = (manifest_path.exists() and json.loads(manifest_path.read_text(encoding="utf-8")) == manifest_for(tmp, rows)
                             and stats_path.exists() and json.loads(stats_path.read_text(encoding="utf-8")) == measure(rows))
        finally:
            tmp.unlink(missing_ok=True)
        print("reports.csv reproduces exactly" if same_rows else "reports.csv DIFFERS from a fresh generation")
        print("MANIFEST.json and STATS.json match" if same_manifest else "MANIFEST.json or STATS.json DIFFERS")
        return 0 if (same_rows and same_manifest) else 1
    write_rows(csv_path, rows)
    manifest_path.write_text(json.dumps(manifest_for(csv_path, rows), indent=2) + "\n", encoding="utf-8")
    stats_path.write_text(json.dumps(measure(rows), indent=2) + "\n", encoding="utf-8")  # counted from the rows, never typed in
    print(f"wrote {len(rows)} reports to {csv_path}")
    return 0


if __name__ == "__main__":
    assert COLUMNS and read_rows  # imported for clarity: the generator writes exactly the schema's columns
    sys.exit(main(sys.argv[1:]))
