"""Merge plan ingredients into grocery lines. No I/O."""

from __future__ import annotations

import re
from fractions import Fraction

from .ingredient_review import plural_key
from .ingredients import AISLES, apply_alias, aisle_for, pantry_key
from .pantry_catalog import in_grocery_catalog, ingredient_name

_VULGAR = {
    "¼": "1/4",
    "½": "1/2",
    "¾": "3/4",
    "⅓": "1/3",
    "⅔": "2/3",
    "⅛": "1/8",
    "⅜": "3/8",
    "⅝": "5/8",
    "⅞": "7/8",
}

_UNIT_ALIASES = {
    "lb": "lb",
    "lbs": "lb",
    "pound": "lb",
    "pounds": "lb",
    "oz": "oz",
    "ounce": "oz",
    "ounces": "oz",
    "fl oz": "fl oz",
    "fluid oz": "fl oz",
    "fluid ounce": "fl oz",
    "fluid ounces": "fl oz",
    "cup": "cup",
    "cups": "cup",
    "tbsp": "tbsp",
    "tablespoon": "tbsp",
    "tablespoons": "tbsp",
    "tsp": "tsp",
    "teaspoon": "tsp",
    "teaspoons": "tsp",
    "clove": "clove",
    "cloves": "clove",
    "head": "head",
    "heads": "head",
    "bunch": "bunch",
    "bunches": "bunch",
    "can": "can",
    "cans": "can",
    "pint": "pint",
    "pints": "pint",
}

_PLURAL = {
    "cup": "cups",
    "clove": "cloves",
    "bunch": "bunches",
    "can": "cans",
    "pint": "pints",
}

# Amounts are digits/fractions only (no whitespace class inside the quantifier), so a long
# run of tabs can't make the engine backtrack across overlapping \s classes (#CodeQL ReDoS).
_PACK_UNIT_RE = re.compile(
    r"^\(\s*"
    r"[\d./]+(?:\s+[\d./]+)*\s*"
    r"(?:fl\s*oz|ounces?|oz|pounds?|lbs?|grams?|g|ml)\s*\)\s*"
    r"(?:packages?|pkgs?|pkg|cans?|jars?|bags?|boxes?)?$",
    re.I,
)
_NUMBER = r"(?:\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d+(?:\.\d+)?)"
# "2", "1 1/2", "about 3", and ranges: "5 to 8", "2-3", "1 or 2".
_AMOUNT_RE = re.compile(
    rf"^(?:about\s+)?{_NUMBER}(?:\s*(?:-|–|to|or)\s*{_NUMBER}(?!\s*%))?",
    re.I,
)
_PAREN_WT_RE = re.compile(
    r"^\(\s*[\d\s./]+\s*(?:fl\s*oz|ounces?|oz|pounds?|lbs?|grams?|g|ml)\s*\)",
    re.I,
)
_UNIT_RE = re.compile(
    r"^(?:fluid\s+ounces?|fl(?:uid)?\s+oz|tablespoons?|teaspoons?|pounds?|ounces?|"
    r"cups?|tbsp|tsp|lbs?|oz|cloves?|heads?|pints?|bunches?|bunch|cans?|"
    r"packages?|pkgs?|pkg|slices?|pinch(?:es)?|dash(?:es)?)\b",
    re.I,
)


# Words a recipe uses to say how an ingredient arrives, as opposed to which one to buy.
# A note made only of these is dropped: "cilantro, chopped" is cilantro. Anything else is
# part of the name, so "beans, black" and "milk, 2%" keep theirs.
_PREP_NOTE_WORDS = frozenset("""
about and at chopped coarsely cooked crumbled crushed cubed cut diced divided drained dried
finely for freshly frozen garnish grated halved into juiced julienned leaves lightly loosely
melted minced more only optional or packed peeled pieces pitted plus quartered rinsed roughly
room seeded served serving shaken shredded sliced slices softened stem stemmed stems strips
taste temperature thawed thickly thinly torn trimmed uncooked washed wedges well zested
""".split())

# Knife work a recipe may put in front of the food. Shelf forms ("crushed tomatoes",
# "shredded mozzarella", "grated parmesan") are deliberately absent from both: those name a
# different product, not a preparation.
_MODIFIER = r"(?:(?:finely|roughly|coarsely|thinly|thickly|freshly|fresh)\s+)*"
# No shop sells these as a product, so dropping them is always safe.
_LEADING_PREP = re.compile(
    rf"^{_MODIFIER}(?:chopped|torn|halved|quartered|peeled|trimmed|stemmed|seeded|cubed"
    r"|julienned)\s+",
    re.I,
)
# These can go either way ("minced garlic" and "sliced almonds" are sold as such), so they
# come off only when the catalog recognizes what's left. "diced" is not here: "diced
# tomatoes" is the canned one, and merging that into fresh tomatoes buys the wrong thing.
_LEADING_PREP_OR_PRODUCT = re.compile(rf"^{_MODIFIER}(?:minced|sliced)\s+", re.I)

_PARENTHETICAL = re.compile(r"\s*\([^)]*\)")
_ANY_PAREN = re.compile(r"\([^()]*\)")
_PACK_SIZE = re.compile(
    r"\(\s*[\d./]+(?:\s+[\d./]+)*\s*(?:fl\s*oz|ounces?|oz|pounds?|lbs?|grams?|g|ml)\s*\)", re.I
)
_ENDS_IN_NUMBER = re.compile(r"\d\s*$")


def without_notes(text: str) -> str:
    """`text` with every parenthetical note dropped.

    "1 1/2 lb (about 1 6oz fillet per person)" is 1 1/2 lb, and "salmon fillet (skin on)" is
    salmon fillet: a note is never scaled, combined or part of what you buy. The one kept is a
    package size right after the amount, "1 (14 oz) can", since that says which can to buy.
    """
    s = text or ""
    if "(" not in s:
        return s

    def drop(m: re.Match) -> str:
        if _PACK_SIZE.fullmatch(m.group(0)) and _ENDS_IN_NUMBER.search(s[: m.start()]):
            return m.group(0)
        return " "

    s = _ANY_PAREN.sub(drop, s)
    return re.sub(r"\s+([,;])", r"\1", _collapse_ws(s)).strip(" ,;")
_COMMA_NOTE = re.compile(r"^(?P<name>[^,]+),(?P<note>.*)$", re.S)
_LEADING_FRESH = re.compile(r"^(?:freshly|fresh)\s+", re.I)
_WORD = re.compile(r"[a-z]+")


def _without_prep_note(name: str) -> str:
    """Drop a trailing note that only says how the ingredient is prepared."""
    found = _COMMA_NOTE.match(name)
    if not found:
        return name
    words = _WORD.findall(found.group("note").lower())
    if not words or any(word not in _PREP_NOTE_WORDS for word in words):
        return name
    return found.group("name").strip()


def grocery_names(raw: str) -> list[str]:
    """`raw` and the shorter names it reduces to, longest first.

    How a recipe writes a preparation is not part of what you buy, so "1/4 cup fresh
    cilantro, chopped" and "cilantro" belong on one line (#90).
    """
    names: list[str] = []
    value = raw or ""
    for shorten in (
        lambda v: v,
        lambda v: _PARENTHETICAL.sub(" ", v),
        _without_prep_note,
        lambda v: _LEADING_FRESH.sub("", v),
        lambda v: _LEADING_PREP.sub("", v),
    ):
        value = re.sub(r"\s+", " ", shorten(value)).strip()
        if value and value not in names:
            names.append(value)
    return names


def grocery_name_without_prep(raw: str) -> str:
    """`raw` with a leading word that might be a preparation dropped ("minced garlic").

    Only used when the catalog recognizes the result, since nothing in the wording tells a
    preparation from a product name.
    """
    return re.sub(r"\s+", " ", _LEADING_PREP_OR_PRODUCT.sub("", raw or "")).strip()


def grocery_item_name(raw: str, aliases: dict[str, str], overrides: dict[str, str], edited_name=None) -> str:
    key = apply_alias(raw, aliases)
    canonical = ingredient_name(key)
    # Shorten only while the catalog doesn't recognize the longer name, so a product whose
    # name carries one of these words ("fresh mozzarella") keeps its own identity.
    if not (edited_name and edited_name(key)) and not in_grocery_catalog(key):
        shorter_names = grocery_names(key)[1:]
        for shorter in shorter_names:
            canonical = ingredient_name(apply_alias(shorter, aliases))
            if (edited_name and edited_name(shorter)) or in_grocery_catalog(shorter):
                break
        else:
            # Last resort: drop a leading preparation, but only onto a name the catalog
            # knows, so "crushed tomatoes" can't quietly become tomatoes.
            plain = grocery_name_without_prep(shorter_names[-1] if shorter_names else key)
            if plain and ((edited_name and edited_name(plain)) or in_grocery_catalog(plain)):
                canonical = ingredient_name(apply_alias(plain, aliases))
    key = overrides.get(pantry_key(key), overrides.get(canonical, canonical))
    resolved = apply_alias(key, aliases)
    return (edited_name and edited_name(resolved)) or ingredient_name(resolved)


def _collapse_ws(text: str) -> str:
    """Join on whitespace without a regex, so long runs of spaces can't backtrack."""
    return " ".join((text or "").split())


def _without_repeat(name: str) -> str:
    """Drop a tail that just repeats the food, in either number.

    A row saved as quantity "1/4 cup cilantro" with name "cilantro" used to join into
    "cilantro cilantro", which then sat on its own grocery line (#90).
    """
    words = name.split()
    for size in range(len(words) // 2, 0, -1):
        tail = plural_key(" ".join(words[-size:]).lower())
        before = plural_key(" ".join(words[-2 * size : -size]).lower())
        if tail and tail == before:
            return " ".join(words[:-size])
    return name


class IngredientQuantities:
    """Parse, normalize, format, scale, and combine ingredient amounts and units."""

    VULGAR = _VULGAR
    UNIT_ALIASES = _UNIT_ALIASES
    PLURAL = _PLURAL
    PACK_UNIT_RE = _PACK_UNIT_RE
    AMOUNT_RE = _AMOUNT_RE
    PAREN_WT_RE = _PAREN_WT_RE
    UNIT_RE = _UNIT_RE

    @classmethod
    def normalize_vulgar(cls, text: str) -> str:
        s = text or ""
        for glyph, frac in cls.VULGAR.items():
            s = s.replace(glyph, f" {frac} ")
        return _collapse_ws(s)

    @classmethod
    def norm_unit(cls, unit: str) -> str:
        u = _collapse_ws(unit).lower().rstrip(".")
        return cls.UNIT_ALIASES.get(u, u)

    @classmethod
    def clean_unit(cls, unit: str) -> str | None:
        u = _collapse_ws(unit)
        # Drop a trailing "of …" without a regex on the whole string.
        of_at = re.search(r"\sof\s", u, flags=re.I)
        if of_at:
            u = u[: of_at.start()].rstrip()
        if not u:
            return ""
        if len(u) > 64:
            return None
        if re.search(r"\d", u):
            if not cls.PACK_UNIT_RE.match(u):
                return None
            packed = u.lower()
            packed = re.sub(r"\bpackages?\b", "pkg", packed)
            packed = re.sub(r"\bpkgs?\b", "pkg", packed)
            return packed
        return cls.norm_unit(u)

    @classmethod
    def parse_qty(cls, text: str) -> tuple[Fraction, str] | None:
        s = cls.normalize_vulgar(without_notes(text))
        if not s:
            return None
        s = re.sub(r"^(?:about|approx(?:imately)?)\s+", "", s, flags=re.I)
        m = re.fullmatch(r"(\d+)\s+(\d+)\s*/\s*(\d+)(?:\s+(.+))?", s)
        if m:
            unit = cls.clean_unit(m.group(4) or "")
            if unit is None:
                return None
            amt = Fraction(int(m.group(1))) + Fraction(int(m.group(2)), int(m.group(3)))
            return amt, unit
        m = re.fullmatch(r"(\d+)\s*/\s*(\d+)(?:\s+(.+))?", s)
        if m:
            unit = cls.clean_unit(m.group(3) or "")
            if unit is None:
                return None
            return Fraction(int(m.group(1)), int(m.group(2))), unit
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s+(.+))?", s)
        if not m:
            return None
        unit = cls.clean_unit(m.group(2) or "")
        if unit is None:
            return None
        return Fraction(m.group(1)), unit

    @classmethod
    def split_line(cls, line: str) -> tuple[str, str]:
        """Pull a leading amount/unit off a recipe line. Keep '2% milk' intact."""
        s = cls.normalize_vulgar(without_notes(re.sub(r"\s+", " ", (line or "").strip())))
        if not s:
            return "", ""
        if re.match(r"^\d+\s*%", s):
            return "", s
        rest = s
        qty_parts: list[str] = []
        for pattern in (cls.AMOUNT_RE, cls.PAREN_WT_RE, cls.UNIT_RE, cls.PAREN_WT_RE):
            m = pattern.match(rest)
            if m:
                qty_parts.append(m.group(0).strip())
                rest = rest[m.end() :].lstrip()
        if not qty_parts:
            m = cls.UNIT_RE.match(rest)
            if m and rest[m.end() :].strip():
                return m.group(0).strip(), rest[m.end() :].lstrip()
            return "", s
        if not rest:
            return " ".join(qty_parts), ""
        return " ".join(qty_parts), rest

    @classmethod
    def coerce_qty_name(cls, quantity: str, name: str) -> tuple[str, str]:
        """Fix lines saved as quantity '1' + name 'cup yogurt' (or unit-only names)."""
        qty = without_notes(re.sub(r"\s+", " ", (quantity or "").strip()))
        nam = without_notes(re.sub(r"\s+", " ", (name or "").strip()))
        line = f"{qty} {nam}".strip()
        if not line:
            return "", ""
        parsed_qty, parsed_name = cls.split_line(line)
        if parsed_name:
            return parsed_qty, _without_repeat(parsed_name)
        if nam:
            return qty, nam
        return parsed_qty, parsed_name

    @classmethod
    def format_qty(cls, amount: Fraction, unit: str) -> str:
        if amount.denominator == 1:
            num = str(amount.numerator)
        elif amount.denominator in (2, 3, 4, 8):
            whole = amount.numerator // amount.denominator
            rest = amount - whole
            if whole and rest:
                num = f"{whole} {rest.numerator}/{rest.denominator}"
            else:
                num = f"{amount.numerator}/{amount.denominator}"
        else:
            num = f"{float(amount):g}"
        shown = unit
        if unit in cls.PLURAL and amount > 1:
            shown = cls.PLURAL[unit]
        return f"{num} {shown}".strip()

    @classmethod
    def scale_quantity(cls, text: str, factor: Fraction) -> str:
        qty = (text or "").strip()
        if not qty or factor == 1:
            return qty
        parsed = cls.parse_qty(qty)
        if not parsed:
            return qty
        amount, unit = parsed
        return cls.format_qty(amount * factor, unit)

    @classmethod
    def combine_quantities(cls, parts: list[str]) -> str:
        by_unit: dict[str, Fraction] = {}
        order: list[str] = []
        leftover: list[str] = []
        flat: list[str] = []
        for raw in parts:
            qty = (raw or "").strip()
            if not qty:
                continue
            if " + " in qty:
                flat.extend(bit.strip() for bit in qty.split(" + ") if bit.strip())
            else:
                flat.append(qty)
        for qty in flat:
            parsed = cls.parse_qty(qty)
            if not parsed:
                leftover.append(qty)
                continue
            amount, unit = parsed
            if unit not in by_unit:
                by_unit[unit] = Fraction(0)
                order.append(unit)
            by_unit[unit] += amount
        bits = [cls.format_qty(by_unit[u], u) for u in order]
        bits.extend(leftover)
        return " + ".join(bits)


_norm_unit = IngredientQuantities.norm_unit
normalize_vulgar = IngredientQuantities.normalize_vulgar
_clean_unit = IngredientQuantities.clean_unit
parse_qty = IngredientQuantities.parse_qty
split_ingredient_line = IngredientQuantities.split_line
coerce_qty_name = IngredientQuantities.coerce_qty_name
format_qty = IngredientQuantities.format_qty
scale_quantity = IngredientQuantities.scale_quantity
combine_quantities = IngredientQuantities.combine_quantities


def merge_grocery(
    slot_ings: list[dict],
    pantry_have: set[str],
    never_shop: set[str],
    aliases: dict[str, str],
    overrides: dict[str, str] | None = None,
    edited_name=None,
) -> list[dict]:
    """slot_ings items: {name, quantity, recipe_id, recipe_name}."""
    swaps = overrides or {}
    grouped: dict[str, dict] = {}
    for row in slot_ings:
        qty, raw = coerce_qty_name(row.get("quantity") or "", row.get("name") or "")
        key = grocery_item_name(raw, aliases, swaps, edited_name)
        if not key:
            continue
        cur = grouped.get(key)
        if not cur:
            cur = {
                "name": key,
                "quantities": [],
                "meals": [],
                "aisle": aisle_for(key),
            }
            grouped[key] = cur
        if qty:
            cur["quantities"].append(qty)
        rid = row.get("recipe_id")
        rname = row.get("recipe_name") or ""
        existing = next((m for m in cur["meals"] if rid is not None and m.get("id") == rid), None)
        if existing:
            if qty:
                prev = existing.get("quantity") or ""
                existing["quantity"] = combine_quantities([prev, qty] if prev else [qty])
        elif rid is not None or rname:
            cur["meals"].append({"id": rid, "name": rname, "quantity": qty})

    have = {grocery_item_name(n, aliases, swaps, edited_name) for n in pantry_have}
    staples = {grocery_item_name(n, aliases, swaps, edited_name) for n in never_shop}
    lines = []
    for key, cur in grouped.items():
        owned = key in have or any(key in h or h in key for h in have if h)
        staple = key in staples
        lines.append(
            {
                "name": key,
                "quantity": combine_quantities(cur["quantities"]),
                "aisle": cur["aisle"],
                "from_pantry": owned,
                "never_shop": staple,
                "checked": staple,
                "used_by": [m["name"] for m in cur["meals"] if m.get("name")],
                "used_in": cur["meals"],
            }
        )
    aisle_order = {aisle: index for index, aisle in enumerate(AISLES)}
    lines.sort(key=lambda x: (aisle_order.get(x["aisle"], 9), x["name"]))
    return lines


class IngredientQuantityTypes(IngredientQuantities):
    """Catalog quantity types built on IngredientQuantities' unit and amount rules."""

    UNIT_ALIASES = {
        **IngredientQuantities.UNIT_ALIASES,
        "count": "count",
        "item": "count",
        "items": "count",
        "# of items": "count",
        "each": "count",
        "unit": "count",
        "units": "count",
        "whole": "count",
        "pkg": "pkg",
        "pkgs": "pkg",
        "package": "pkg",
        "packages": "pkg",
        "jar": "jar",
        "jars": "jar",
        "bag": "bag",
        "bags": "bag",
        "box": "box",
        "boxes": "box",
        "bottle": "bottle",
        "bottles": "bottle",
        "quart": "quart",
        "quarts": "quart",
        "qt": "quart",
        "qts": "quart",
        "gallon": "gallon",
        "gallons": "gallon",
        "gal": "gallon",
        "slice": "slice",
        "slices": "slice",
        "g": "g",
        "gram": "g",
        "grams": "g",
        "kg": "kg",
        "kilogram": "kg",
        "kilograms": "kg",
        "ml": "ml",
        "milliliter": "ml",
        "milliliters": "ml",
        "l": "l",
        "liter": "l",
        "liters": "l",
    }
    CHOICES = (
        ("count", "# of items"),
        ("oz", "Ounce (oz)"),
        ("lb", "Pound (lb)"),
        ("can", "Can"),
        ("pkg", "Package"),
        ("jar", "Jar"),
        ("bag", "Bag"),
        ("box", "Box"),
        ("bottle", "Bottle"),
        ("cup", "Cup"),
        ("tbsp", "Tablespoon (tbsp)"),
        ("tsp", "Teaspoon (tsp)"),
        ("fl oz", "Fluid ounce (fl oz)"),
        ("pint", "Pint"),
        ("quart", "Quart"),
        ("gallon", "Gallon"),
        ("bunch", "Bunch"),
        ("head", "Head"),
        ("clove", "Clove"),
        ("slice", "Slice"),
        ("g", "Gram (g)"),
        ("ml", "Milliliter (ml)"),
    )
    _COUNT_WORDS = frozenset(
        {
            "large",
            "medium",
            "small",
            "whole",
            "fillet",
            "fillets",
            "filet",
            "filets",
            "breast",
            "breasts",
            "thigh",
            "thighs",
            "chop",
            "chops",
            "steak",
            "steaks",
            "piece",
            "pieces",
            "link",
            "links",
            "patty",
            "patties",
            "ear",
            "ears",
        }
    )
    _IGNORED_UNITS = frozenset({"pinch", "pinches", "dash", "dashes"})
    _PRIORITY = {
        u: idx
        for idx, u in enumerate(
            (
                "l",
                "ml",
                "kg",
                "g",
                "tsp",
                "tbsp",
                "cup",
                "fl oz",
                "gallon",
                "quart",
                "pint",
                "slice",
                "clove",
                "head",
                "bunch",
                "count",
                "oz",
                "lb",
                "bottle",
                "box",
                "bag",
                "jar",
                "pkg",
                "can",
            )
        )
    }

    @classmethod
    def normalize(cls, raw: str) -> str:
        """Normalize standard quantity types while preserving custom values."""
        cleaned = _collapse_ws(raw).lower().rstrip(".")
        if not cleaned:
            return ""
        return cls.UNIT_ALIASES.get(cleaned, cleaned[:40])

    @classmethod
    def _unit_from_tail(cls, tail: str) -> str:
        rest = cls.PAREN_WT_RE.sub("", tail).strip()
        if not rest:
            return "count"
        words = rest.lower().split()
        if len(words) > 1 and words[0] in {"large", "medium", "small"}:
            words = words[1:]
            if words[0].rstrip(".,") not in cls.UNIT_ALIASES:
                return "count"
        if len(words) >= 2:
            two = f"{words[0].rstrip('.')} {words[1].rstrip('.')}"
            if two in cls.UNIT_ALIASES:
                return cls.UNIT_ALIASES[two]
        first = words[0].rstrip(".,")
        if first in cls._IGNORED_UNITS:
            return ""
        if first in cls._COUNT_WORDS:
            return "count"
        return cls.UNIT_ALIASES.get(first, "")

    @classmethod
    def measure_type(cls, text: str) -> str:
        """Extract the quantity type from a recipe measurement using the parent parser."""
        parsed = cls.parse_qty(text)
        if parsed is not None:
            _amount, unit = parsed
            if not unit:
                return "count"
            return cls._unit_from_tail(unit)
        s = cls.normalize_vulgar(text)
        amt = cls.AMOUNT_RE.match(s)
        if not amt:
            return ""
        return cls._unit_from_tail(s[amt.end() :].lstrip())

    @classmethod
    def matches(cls, quantity: str, expected: str) -> bool:
        """Every measurement on an ingredient line must use the saved catalog type."""
        for part in quantity.split(" + "):
            detected = cls.measure_type(part)
            if not detected:
                parsed = cls.parse_qty(part)
                detected = cls.normalize(parsed[1]) if parsed else ""
            if detected != expected:
                return False
        return True

    @classmethod
    def suggest(cls, name: str, zone: str, quantities: list[str]) -> str:
        """Suggest a quantity type from recipe measurements, falling back to name/zone."""
        counts: dict[str, int] = {}
        for raw in quantities:
            for part in (raw or "").split(" + "):
                unit = cls.measure_type(part)
                if unit:
                    counts[unit] = counts.get(unit, 0) + 1
        if counts:
            return max(counts, key=lambda u: (counts[u], cls._PRIORITY.get(u, -1), u))
        lowered = pantry_key(name)
        if re.search(r"\bcanned\b", lowered):
            return "can"
        if re.search(r"\bjar(?:red)?\b", lowered):
            return "jar"
        if zone == "freezer" and re.search(r"\bfrozen\b", lowered):
            return "bag"
        if re.search(r"\bgarlic\b", lowered):
            return "clove"
        if re.search(r"\b(?:cilantro|parsley|dill|mint|basil|scallions?|green onions?|kale|chard)\b", lowered):
            return "bunch"
        if re.search(r"\b(?:lettuce|romaine|cabbage|cauliflower|broccoli)\b", lowered):
            return "head"
        if re.search(
            r"\b(?:eggs?|fillets?|filets?|breasts?|thighs?|chops?|steaks?|burgers?|patt(?:y|ies)|"
            r"sausages?|hot dogs?|buns?|rolls?|bagels?|pitas?|tortillas?|avocados?|onions?|"
            r"shallots?|lemons?|limes?|oranges?|apples?|bananas?|pears?|peaches?|plums?|"
            r"potatoes?|sweet potatoes?|tomatoes?|peppers?|cucumbers?|zucchini|eggplant|squash)\b",
            lowered,
        ):
            return "count"
        if re.search(
            r"\b(?:oil|vinegar|broth|stock|milk|cream|juice|wine|sauce|syrup|honey|dressing|marinara|salsa)\b",
            lowered,
        ):
            return "cup"
        if zone == "spices":
            return "tsp"
        if zone == "produce":
            return "count"
        if zone in ("fridge", "freezer"):
            return "oz"
        return "count"
