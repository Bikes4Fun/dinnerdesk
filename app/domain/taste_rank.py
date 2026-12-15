"""Rank meals from Taste Lab likes, passes, and avoid lists. No I/O. Not a trained model.

A meal that fails a hard filter is dropped. The rest get a fixed score. Meals are then
picked greedily, and each pick updates the grocery pool before the next score.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app.perf import Laps

from .categories import categorize
from .families import family_of
from .neighbors import DIM, cosine, meal_vector, unit
from .suggest import DEFAULT_WEIGHTS, SuggestionWeights, pick_suggestions, shop_set

EGG = re.compile(r"(^|[^a-z])eggs?([^a-z]|$)")
BROTH = re.compile(r"chicken or vegetable broth", re.I)

# Same words Taste Lab uses when someone marks a dislike, allergen, or diet.
KEYS = {
    "soy": ["soy", "soya", "tofu", "edamame", "tempeh", "miso"],
    "peanut": ["peanut"],
    "tree-nuts": ["almond", "walnut", "pecan", "cashew", "pistachio", "hazelnut", "macadamia"],
    "dairy": ["milk", "butter", "cheese", "cream", "yogurt", "yoghurt", "parmesan", "feta", "mozzarella", "cheddar", "whey", "ghee"],
    "egg": ["egg"],
    "gluten": ["wheat", "flour", "bread", "pasta", "spaghetti", "linguine", "penne", "couscous", "panko", "breadcrumb", "soy sauce",
              "buns", " rolls", "pita", "naan", "bagel", "crouton", "cracker", "biscuit", "gnocchi", "fettuccine", "rotini",
              "rigatoni", "farfalle", "orzo", "macaroni", "lasagna", "ziti", "tortellini", "ravioli", "egg noodle",
              "lo mein", "ramen", "udon", "wonton", "barley", "bulgur", "farro", "semolina", "seitan", "hoisin",
              "teriyaki", "stir-fry sauce"],
    "sesame": ["sesame", "tahini"],
    "fish": ["salmon", "tuna", "cod", "halibut", "tilapia", "trout", "anchovy", "fish"],
    "shellfish": ["shrimp", "prawn", "crab", "lobster", "clam", "mussel", "oyster", "scallop"],
    "poultry": ["chicken", "turkey", "duck", "goose", "quail", "pheasant", "cornish hen", "poultry"],
    # " ham" so graham crackers and champagne vinegar pass. Gelatin and lard for alpha-gal.
    # Turkey bacon and chicken sausage are blocked too: safer for an allergy than guessing.
    "red-meat": ["beef", "steak", "pork", "lamb", "veal", "venison", "bison", "goat meat", "bacon", " ham", "prosciutto",
              "pancetta", "sausage", "chorizo", "pepperoni", "salami", "hot dog", "bratwurst", "kielbasa",
              "andouille", "meatball", "ground meat", "lard", "gelatin"],
    "cilantro": ["cilantro", "coriander"],
    "mushrooms": ["mushroom"],
    "onions": ["onion"],
    "bell peppers": ["bell pepper"],
    "olives": ["olive"],
    "goat cheese": ["goat cheese", "chèvre", "chevre"],
    "nuts": ["almond", "walnut", "pecan", "cashew", "pistachio", "hazelnut", "peanut"],
    "beans": ["black bean", "kidney bean", "pinto bean", "white bean", "chickpea", "garbanzo", "lentil", "cannellini"],
    "tofu": ["tofu"],
    "eggplant": ["eggplant"],
    "brussels sprouts": ["brussels sprout", "brussel sprout"],
    "coconut": ["coconut"],
    "meat": ["chicken", "beef", "pork", "turkey", "lamb", "bacon", "sausage", "steak", "ham", "prosciutto"],
    "spicy": ["spicy", "jalapeño", "jalapeno", "sriracha", "chili flake", "cayenne", "hot sauce"],
}
AVOID_ALIAS = {"peanuts": "peanut"}


def _words(*groups: str, extra: tuple[str, ...] = ()) -> list[str]:
    out: list[str] = []
    for group in groups:
        out.extend(KEYS[group])
    out.extend(extra)
    return out


DIET_BLOCKS = {
    "vegan": _words("meat", "fish", "shellfish", "dairy", "egg", extra=("honey",)),
    "vegetarian": _words("meat", "fish", "shellfish"),
    "pescatarian": _words("meat"),
    "gluten-free": _words("gluten"),
    "dairy-free": _words("dairy"),
}


class Taste:
    def __init__(
        self,
        liked: set[str],
        passed: set[str],
        blocks: list[list[str]],
        max_minutes: int | None,
        from_lab: bool,
    ):
        self.liked = liked
        self.passed = passed
        self.plan_liked: set[str] = set()
        self.cooked_liked: set[str] = set()
        self.hearted: set[str] = set()
        # Marked To try: not liked yet, but they want meals like it.
        self.to_try: set[str] = set()
        # Meals from a plan they declined lately. Kept out unless nothing else fits.
        self.held_back: set[int] = set()
        # How many of the last few suggested plans each meal was in.
        self.recent: dict[int, int] = {}
        self.blocks = blocks
        self.like_ings: dict[str, float] = {}
        self.pass_ings: dict[str, float] = {}
        self.max_minutes = max_minutes
        self.from_lab = from_lab
        self.like_vec: tuple[float, ...] | None = None
        self.pass_vec: tuple[float, ...] | None = None
        self.recipes: list[dict] = []


def recipe_text(name: str, ingredients: list[str]) -> str:
    kept = [item for item in ingredients if item and not BROTH.search(item)]
    return f"{name} {' | '.join(kept)}".lower()


def hits(blob: str, keys: list[str]) -> bool:
    for key in keys:
        if key == "egg":
            if EGG.search(blob):
                return True
        elif key in blob:
            return True
    return False


def _keys(recipe: dict) -> set[str]:
    found = {str(recipe["id"])}
    for key in recipe.get("keys") or []:
        if key is not None and str(key) != "":
            found.add(str(key))
    return found


def _groups(ids: list) -> list[list[str]]:
    groups = []
    for raw in ids:
        key = str(raw).strip().lower()
        if not key:
            continue
        key = AVOID_ALIAS.get(key, key)
        if key in KEYS:
            groups.append(KEYS[key])
        elif len(key) >= 3:
            groups.append([key])
    return groups


def _account(snap: dict, index: int) -> str:
    return str(snap.get("account_id") or snap.get("id") or index)


def _latest_by_account(snapshots: list[dict]) -> list[dict]:
    latest: dict[str, dict] = {}
    for index, snap in enumerate(snapshots):
        if isinstance(snap, dict):
            latest[_account(snap, index)] = snap
    return list(latest.values())


def _lab_votes(snap: dict) -> tuple[dict[str, bool], dict[str, bool]]:
    """Swipe votes, then plan approvals. A swipe on the same meal replaces the plan vote."""
    swipes: dict[str, bool] = {}
    plans: dict[str, bool] = {}
    for swipe in snap.get("swipes") or []:
        if not isinstance(swipe, dict):
            continue
        rid = str(swipe.get("recipe_id") or "")
        if rid:
            swipes[rid] = bool(swipe.get("liked"))
    for plan in snap.get("plans") or []:
        if not isinstance(plan, dict):
            continue
        verdict = plan.get("verdict")
        if verdict not in ("up", "down"):
            continue
        liked = verdict == "up"
        for rid in plan.get("recipe_ids") or []:
            key = str(rid)
            if key and key not in swipes:
                plans[key] = liked
    return swipes, plans


def _votes_by_account(
    snapshots: list[dict],
) -> tuple[dict[str, dict[str, bool]], dict[str, dict[str, bool]]]:
    """Later snapshot wins per meal. A swipe in that snapshot drops the plan vote."""
    swipes: dict[str, dict[str, bool]] = {}
    plans: dict[str, dict[str, bool]] = {}
    for index, snap in enumerate(snapshots):
        if not isinstance(snap, dict):
            continue
        account = _account(snap, index)
        swipe_votes, plan_votes = _lab_votes(snap)
        swipes.setdefault(account, {}).update(swipe_votes)
        kept = plans.setdefault(account, {})
        kept.update(plan_votes)
        for rid in swipe_votes:
            kept.pop(rid, None)
    return swipes, plans


def _marks(by_account: dict[str, dict[str, bool]]) -> dict[str, list[bool]]:
    marks: dict[str, list[bool]] = {}
    for votes in by_account.values():
        for rid, up in votes.items():
            marks.setdefault(rid, []).append(up)
    return marks


def _passed(marks: dict[str, list[bool]]) -> set[str]:
    return {rid for rid, votes in marks.items() if False in votes}


def _liked(marks: dict[str, list[bool]], passed: set[str]) -> set[str]:
    return {rid for rid, votes in marks.items() if rid not in passed and True in votes}


def _filters(snapshots: list[dict], diets: list[str] | None, avoids: list[str] | None):
    lab_diets: set[str] = set()
    dislike_ids: list[str] = []
    allergen_ids: list[str] = []
    for snap in _latest_by_account(snapshots):
        profile = snap.get("profile") if isinstance(snap.get("profile"), dict) else {}
        dislike_ids.extend(str(item) for item in (profile.get("dislikes") or []))
        allergen_ids.extend(str(item) for item in (profile.get("allergens") or []))
        for diet in profile.get("diets") or []:
            lab_diets.add(str(diet).strip().lower())
    household = {str(diet).strip().lower() for diet in (diets or []) if str(diet).strip()}
    blocks = _groups(dislike_ids + allergen_ids + list(avoids or []))
    for diet in lab_diets | household:
        block = DIET_BLOCKS.get(diet)
        if block:
            blocks.append(block)
    return blocks, lab_diets, dislike_ids, allergen_ids


def learn(
    snapshots: list[dict],
    recipes: list[dict],
    *,
    diets: list[str] | None = None,
    avoids: list[str] | None = None,
    max_minutes: int | None = None,
    aliases: dict[str, str] | None = None,
    overrides: dict[str, str] | None = None,
    skip: set[str] | None = None,
) -> Taste:
    """Current filters from each person's latest snapshot. Swipes accumulate across sessions.

    A later swipe on the same meal replaces the earlier one. A pass from anyone drops that meal.
    """
    swipe_accounts, plan_accounts = _votes_by_account(snapshots)
    passed = _passed(_marks(swipe_accounts)) | _passed(_marks(plan_accounts))
    liked = _liked(_marks(swipe_accounts), passed)
    plan_liked = _liked(_marks(plan_accounts), passed | liked)
    blocks, lab_diets, dislike_ids, allergen_ids = _filters(snapshots, diets, avoids)
    from_lab = bool(
        liked or plan_liked or passed or dislike_ids or allergen_ids or (lab_diets - {"omnivore"})
    )
    taste = Taste(liked, passed, blocks, max_minutes, from_lab)
    taste.plan_liked = plan_liked
    taste.recipes = list(recipes)
    _fit(taste, recipes, aliases or {}, overrides or {}, skip or set())
    return taste


def promote(taste: Taste, recipes: list[dict], recipe_ids: set[int]) -> None:
    """A household thumbs-up is the newest word on a meal and replaces an older pass."""
    wanted = {int(rid) for rid in recipe_ids}
    for recipe in recipes:
        if int(recipe["id"]) not in wanted:
            continue
        keys = _keys(recipe)
        taste.passed -= keys
        taste.liked |= keys


def _signal_weight(
    keys: set[str], taste: Taste, weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> tuple[float, float]:
    if keys & taste.passed:
        return 0.0, weights.like_weight
    if keys & taste.cooked_liked:
        return weights.cooked_weight, 0.0
    if keys & taste.liked or keys & taste.hearted or keys & taste.to_try:
        return weights.like_weight, 0.0
    if keys & taste.plan_liked:
        return weights.plan_weight, 0.0
    return 0.0, 0.0


def _shop(recipe: dict, aliases: dict[str, str], overrides: dict[str, str], skip: set[str]) -> set[str]:
    return shop_set(recipe.get("ingredients") or [], aliases, overrides, skip)


def _fit(
    taste: Taste,
    recipes: list[dict],
    aliases: dict[str, str],
    overrides: dict[str, str],
    skip: set[str],
    weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> None:
    """Ingredient counts and like/pass centroids from the meals they already judged."""
    like_ings: dict[str, float] = {}
    pass_ings: dict[str, float] = {}
    like = [0.0] * DIM
    passed = [0.0] * DIM
    like_w = 0.0
    pass_w = 0.0
    seen: set[int] = set()
    for recipe in recipes:
        rid = int(recipe["id"])
        if rid in seen:
            continue
        seen.add(rid)
        weight_like, weight_pass = _signal_weight(_keys(recipe), taste, weights)
        if not weight_like and not weight_pass:
            continue
        shop = _shop(recipe, aliases, overrides, skip)
        target = like_ings if weight_like else pass_ings
        weight = weight_like or weight_pass
        for ing in shop:
            target[ing] = target.get(ing, 0.0) + weight
        vec = meal_vector(tuple(sorted(shop)))
        if vec is None:
            continue
        bucket, bucket_w = (like, weight_like) if weight_like else (passed, weight_pass)
        for dim, value in enumerate(vec):
            bucket[dim] += value * bucket_w
        if weight_like:
            like_w += weight_like
        else:
            pass_w += weight_pass
    taste.like_ings = like_ings
    taste.pass_ings = pass_ings
    taste.like_vec = unit(like) if like_w else None
    taste.pass_vec = unit(passed) if pass_w else None


def _apply_household(taste: Taste, recipes: list[dict], favorites: set[int], cooked: set[int],
                     to_try: set[int] | None = None) -> None:
    """A heart counts like a thumbs-up. A heart on a meal they cooked counts for more.

    A To try meal isn't liked yet, but meals like it are found the same way.
    """
    by_id = {int(recipe["id"]): recipe for recipe in recipes}
    done = {int(rid) for rid in cooked}
    # A To try meal may be outside these candidates (in the backup tier), so look in every
    # meal taste learned from too.
    learned = {int(recipe["id"]): recipe for recipe in taste.recipes}
    for rid in to_try or set():
        recipe = by_id.get(int(rid)) or learned.get(int(rid))
        if recipe and not _keys(recipe) & taste.passed:
            taste.to_try |= _keys(recipe)
    for rid in favorites:
        recipe = by_id.get(int(rid))
        if not recipe:
            continue
        keys = _keys(recipe)
        if keys & taste.passed:
            continue
        taste.hearted |= keys
        if int(rid) in done:
            taste.cooked_liked |= keys
            taste.liked -= keys
            taste.plan_liked -= keys
        else:
            taste.plan_liked -= keys


def _direct_bonus(
    keys: set[str], taste: Taste, weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> tuple[float, str | None]:
    if keys & taste.cooked_liked:
        return weights.cooked_bonus, "you cooked this"
    if keys & taste.liked:
        return weights.like_bonus, "you liked this"
    if keys & taste.hearted:
        return weights.like_bonus, "favorite"
    if keys & taste.plan_liked:
        return weights.plan_bonus, "from a plan you approved"
    return 0.0, None


def _ingredient_bonus(
    shop: set[str], taste: Taste, weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> tuple[float, str | None]:
    if not shop or not (taste.like_ings or taste.pass_ings):
        return 0.0, None
    scores = []
    for ing in shop:
        likes = taste.like_ings.get(ing, 0)
        passes = taste.pass_ings.get(ing, 0)
        if likes or passes:
            scores.append((likes + 1) / (likes + passes + 2) - 0.5)
    if not scores:
        return 0.0, None
    mean = sum(scores) / len(scores)
    reason = "similar to meals you liked" if mean > weights.ingredient_reason else None
    return mean * weights.ingredient_scale, reason


def _role_counts(ings: dict[str, float]) -> tuple[dict[str, float], dict[str, str]]:
    totals: dict[str, float] = {}
    example: dict[str, str] = {}
    for name, count in ings.items():
        role = family_of(name)
        if not role:
            continue
        totals[role] = totals.get(role, 0.0) + count
        example.setdefault(role, name)
    return totals, example


def _sibling(
    shop: set[str], taste: Taste, weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> tuple[float, str | None]:
    if not shop or not taste.like_ings:
        return 0.0, None
    likes, example = _role_counts(taste.like_ings)
    passes, _ = _role_counts(taste.pass_ings)
    for ing in shop:
        if taste.like_ings.get(ing):
            continue
        role = family_of(ing)
        if not role:
            continue
        if likes.get(role, 0) > passes.get(role, 0):
            return weights.sibling_bonus, f"another {role}, like the {example[role]} you liked"
    return 0.0, None


def _near(
    shop: set[str], taste: Taste, weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> tuple[float, str | None]:
    liked = taste.like_vec
    if not shop or liked is None:
        return 0.0, None
    vec = meal_vector(tuple(sorted(shop)))
    if vec is None:
        return 0.0, None
    like_cos = cosine(vec, liked)
    passed = taste.pass_vec
    pass_cos = cosine(vec, passed) if passed is not None else 0.0
    if like_cos <= pass_cos:
        return 0.0, None
    gap = like_cos - pass_cos - weights.neighbor_floor
    if gap <= 0:
        return 0.0, None
    return gap * weights.neighbor_bonus, "near a meal you liked"


def _time_bonus(
    recipe: dict, taste: Taste, weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> float:
    minutes = recipe.get("cooking_minutes")
    if not taste.max_minutes or not minutes:
        return 0.0
    if minutes > taste.max_minutes:
        return weights.over_time
    return weights.under_time


def _unasked_diet(recipe: dict, taste: Taste) -> bool:
    """A plain household did not ask for vegan, gluten-free, low-carb, and the rest."""
    diets = {str(d).lower() for d in (getattr(taste, "diets", None) or ["omnivore"])}
    tags = {str(t).lower() for t in (recipe.get("tags") or [])}
    needed = {
        "vegan": "vegan",
        "vegetarian": "vegetarian",
        "gluten_free": "gluten-free",
        "dairy_free": "dairy-free",
        "egg_free": "egg-free",
        "grain_free": "grain-free",
        "low_carb": "low-carb",
        "low_carb_pasta": "low-carb",
        "poultry_free": "poultry-free",
        "red_meat_free": "red-meat-free",
    }
    return any(tag in tags and required not in diets for tag, required in needed.items())


def _reason(reasons: list[str], text: str | None) -> None:
    if text and text not in reasons:
        reasons.append(text)


def _adjust(recipe: dict, taste: Taste, aliases: dict[str, str], overrides: dict[str, str], skip: set[str],
            shop: set[str] | None = None, allow_downvoted: bool = False,
            weights: SuggestionWeights = DEFAULT_WEIGHTS):
    keys = _keys(recipe)
    if keys & taste.passed and not allow_downvoted:
        return 0.0, [], True
    if int(recipe["id"]) in taste.held_back and not allow_downvoted:
        return 0.0, [], True
    if taste.blocks:
        blob = recipe_text(recipe.get("name") or "", recipe.get("ingredients") or [])
        if any(hits(blob, group) for group in taste.blocks):
            return 0.0, [], True
    if _unasked_diet(recipe, taste):
        return 0.0, [], True
    bonus, direct = _direct_bonus(keys, taste, weights)
    bonus += getattr(taste, "suggestion_penalties", {}).get(int(recipe["id"]), 0.0)
    bonus += taste.recent.get(int(recipe["id"]), 0) * weights.recent_penalty
    reasons: list[str] = []
    _reason(reasons, direct)
    if shop is None:
        shop = _shop(recipe, aliases, overrides, skip)
    ing_bonus, ing_reason = _ingredient_bonus(shop, taste, weights)
    bonus += ing_bonus
    if not reasons:
        _reason(reasons, ing_reason)
    sibling, sibling_reason = _sibling(shop, taste, weights)
    bonus += sibling
    if not reasons:
        _reason(reasons, sibling_reason)
    near, near_reason = _near(shop, taste, weights)
    bonus += near
    _reason(reasons, near_reason)
    bonus += _time_bonus(recipe, taste, weights)
    soft, soft_reason = _soft_pref(recipe, taste)
    bonus += soft
    _reason(reasons, soft_reason)
    return bonus, reasons, False


_CUISINE_CATEGORY = {
    "italian": "italian",
    "mexican": "mexican",
    "asian": "asian",
    "american": "comfort",
    "mediterranean": "mediterranean",
    "indian": "curry",
    "curry": "curry",
    "healthy": "healthy",
}
# Cuisines with no category of their own: words in the recipe name.
_CUISINE_NAME_WORDS = {
    "chinese": ("chinese", "kung pao", "general tso", "lo mein", "chow mein", "fried rice", "orange chicken",
                "szechuan", "sichuan", "mapo", "sweet and sour", "egg roll", "potsticker", "char siu", "cashew chicken"),
    "thai": ("thai", "pad see ew", "tom yum", "tom kha", "larb", "satay", "massaman", "panang", "green curry", "red curry"),
    "japanese": ("japanese", "teriyaki", "ramen", "udon", "soba", "miso", "katsu", "sushi", "yakitori", "tempura",
                 "donburi", "poke"),
    "korean": ("korean", "bulgogi", "bibimbap", "kimchi", "gochujang", "galbi", "japchae"),
    "vietnamese": ("vietnamese", "pho", "banh mi", "nuoc cham", "lemongrass"),
    "greek": ("greek", "gyro", "souvlaki", "tzatziki", "spanakopita", "moussaka"),
    "middle-eastern": ("middle eastern", "lebanese", "shawarma", "falafel", "hummus", "kofta", "tahini", "za'atar",
                       "shakshuka", "harissa", "tabbouleh", "fattoush"),
    "french": ("french", "coq au vin", "ratatouille", "bourguignon", "provencal", "provençal", "nicoise", "niçoise",
               "croque", "crepe", "crêpe", "cassoulet", "au gratin"),
    "spanish": ("spanish", "paella", "gazpacho", "patatas bravas", "romesco", "tapas"),
    "southern": ("southern", "fried chicken", "biscuit", "collard", "grits", "cornbread", "pulled pork", "barbecue",
                 "bbq", "hush pupp", "chicken and dumplings"),
    "cajun": ("cajun", "creole", "jambalaya", "gumbo", "etouffee", "étouffée", "po' boy", "po boy", "blackened",
              "red beans and rice"),
    "caribbean": ("caribbean", "jerk", "jamaican", "plantain", "mofongo", "curry goat"),
    "latin-american": ("latin", "cuban", "peruvian", "brazilian", "argentin", "colombian", "venezuelan",
                       "chimichurri", "empanada", "arepa", "pupusa", "lomo saltado", "ropa vieja", "mojo", "ceviche"),
}
_PROTEIN_WORDS = {
    "chicken": ("chicken",),
    "beef": ("beef", "steak"),
    "pork": ("pork",),
    "seafood": ("salmon", "shrimp", "fish", "cod", "tuna", "scallop", "crab"),
    "salmon": ("salmon",),
    "shrimp": ("shrimp", "prawn"),
    "white-fish": ("white fish", "whitefish", "cod", "tilapia", "halibut", "haddock", "pollock", "snapper",
                   "sea bass", "mahi", "flounder", "catfish"),
    "scallops": ("scallop",),
    "tofu": ("tofu",),
    "tempeh": ("tempeh",),
    "beans": ("black bean", "pinto", "kidney bean", "white bean", "cannellini", "navy bean", "refried bean",
              "lentil", "chickpea", "garbanzo"),
    "eggs": ("egg",),
    "sausage": ("sausage", "chorizo", "kielbasa", "andouille", "bratwurst"),
    "turkey": ("turkey",),
    "lamb": ("lamb",),
    "venison": ("venison",),
    "quail": ("quail",),
    "duck": ("duck",),
    "ground chicken": ("ground chicken",),
    "ground turkey": ("ground turkey",),
}


def _soft_pref(recipe: dict, taste: Taste) -> tuple[float, str | None]:
    """Cuisine and protein likes from Filters. They raise or lower a meal; they never reject it."""
    soft = getattr(taste, "soft", None) or {}
    kinds = set(categorize(recipe.get("name") or "", recipe.get("ingredients") or []))
    blob = recipe_text(recipe.get("name") or "", recipe.get("ingredients") or [])
    score = 0.0
    reason = None
    name = (recipe.get("name") or "").lower()
    for cuisine in soft.get("cuisines") or []:
        if _CUISINE_CATEGORY.get(cuisine) in kinds or hits(name, list(_CUISINE_NAME_WORDS.get(cuisine, ()))):
            score += 1.2
            reason = reason or "a cuisine you asked for"
    for protein in soft.get("protein_more") or []:
        if hits(blob, list(_PROTEIN_WORDS.get(protein, ()))):
            score += 1.0
            reason = reason or f"more {protein}"
    for protein in soft.get("protein_less") or []:
        if hits(blob, list(_PROTEIN_WORDS.get(protein, ()))):
            score -= 1.0
    return score, reason


def pick_meals(
    recipes: list[dict],
    taste: Taste,
    pantry: set[str],
    favorites: set[int],
    aliases: dict[str, str],
    want: int,
    overrides: dict[str, str] | None = None,
    skip: set[str] | None = None,
    to_try: set[int] | None = None,
    cooked: set[int] | None = None,
    plan_ings: set[str] | None = None,
    laps: Laps | None = None,
    allow_downvoted: bool = False,
    weights: SuggestionWeights = DEFAULT_WEIGHTS,
    prior: list[dict] | None = None,
) -> list[dict]:
    """allow_downvoted keeps meals the household passed on, rated 👎 or declined lately, for a
    backup pick.

    prior are meals already picked for this plan by an earlier pass; their familiar ones count
    toward the familiar cap."""
    swaps = overrides or {}
    ignored = skip or set()
    _apply_household(taste, recipes, favorites, cooked or set(), to_try)
    known = {int(recipe["id"]): recipe for recipe in taste.recipes}
    for recipe in recipes:
        known[int(recipe["id"])] = recipe
    _fit(taste, list(known.values()), aliases, swaps, ignored, weights)
    if laps:
        laps.lap("fit")

    def adjust(recipe, shop=None):
        return _adjust(recipe, taste, aliases, swaps, ignored, shop=shop, allow_downvoted=allow_downvoted, weights=weights)

    return pick_suggestions(
        recipes,
        pantry,
        plan_ings or set(),
        set(),
        aliases,
        want,
        adjust,
        swaps,
        ignored,
        to_try,
        laps=laps,
        weights=weights,
        familiar=_familiar(recipes, taste, to_try, cooked),
        prior_picks=len(prior or []),
        prior_familiar=sum(1 for row in prior or [] if row.get("familiar")),
    )


def _familiar(recipes: list[dict], taste: Taste, to_try: set[int] | None, cooked: set[int] | None) -> set[int]:
    """Meals the household already knows: liked, hearted, approved, cooked or marked To try."""
    known = taste.liked | taste.hearted | taste.cooked_liked | taste.plan_liked
    ids = {int(rid) for rid in (to_try or set()) | (cooked or set())}
    return {int(r["id"]) for r in recipes if int(r["id"]) in ids or _keys(r) & known}


def suggestion_note(count: int, taste: Taste) -> str:
    if count <= 0:
        return "No meals matched your tastes. Add meals from Recipes."
    noun = "meal" if count == 1 else "meals"
    if taste.from_lab:
        return f"Suggested {count} {noun} from Taste Lab."
    return f"Suggested {count} {noun} from your favorites and pantry."


_LIKED_REASONS = {"you liked this", "favorite", "from a plan you approved"}
_LIKED_PREFIXES = ("similar to meals you liked", "near a meal you liked", "another ")


def reasons_summary(reasons: list[list[str]]) -> str:
    """One short line for the whole plan instead of a line under every meal.

    Each meal counts once per group: cooked before, liked (heart, thumbs-up, approved
    plan, or like a liked meal), to try, and uses pantry food. Empty groups are left out.
    """
    cooked = liked = to_try = pantry = 0
    for lines in reasons:
        if "you cooked this" in lines:
            cooked += 1
        elif any(line in _LIKED_REASONS or line.startswith(_LIKED_PREFIXES) for line in lines):
            liked += 1
        if "to try" in lines:
            to_try += 1
        if any(line.startswith("uses ") and line.endswith(" from pantry") for line in lines):
            pantry += 1
    parts = []
    if cooked:
        parts.append(f"{cooked} you've cooked")
    if liked:
        parts.append(f"{liked} {'matches' if liked == 1 else 'match'} your tastes")
    if to_try:
        parts.append(f"{to_try} to try")
    if pantry:
        parts.append(f"{pantry} {'uses' if pantry == 1 else 'use'} your pantry")
    return " · ".join(parts)


# A declined plan's meals stay out of suggestions for this many days.
DECLINE_HOLD_DAYS = 7


def held_back(history: list[dict], days: int = DECLINE_HOLD_DAYS, now: datetime | None = None) -> set[int]:
    """Meals from plans declined in the last `days` days, unless a later plan approved them.

    Declining says "not this week", not "we don't like these": it doesn't lower their rank.
    Counted in days, not plans, so declining plan after plan can't use the hold up.
    """
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    suggested = [h for h in history if h.get("suggested_recipe_ids")]
    held: set[int] = set()
    for i, plan in enumerate(suggested):
        if plan.get("decision") != "decline" or datetime.fromisoformat(plan.get("reviewed_at") or "1970-01-01T00:00:00+00:00") < cutoff:
            continue
        approved = {int(rid) for h in suggested[i + 1:] if h.get("decision") == "approve" for rid in h["suggested_recipe_ids"]}
        held |= {int(rid) for rid in plan["suggested_recipe_ids"]} - approved
    return held


# A new plan may share at most half its meals with each of this many latest declined plans.
RECENT_DECLINED_PLANS = 10

# A meal past that cap stays when the best meal still under it scores at least this much worse.
# About one repeat-decline penalty, so a close call keeps the cap.
OVERLAP_SCORE_GAP = 3.0

# How many of those meals one plan may keep.
OVERLAP_EXCEPTIONS = 2


def avoid_repeat_plans(ranked: list[dict], count: int, declined: list[set[int]]) -> list[dict]:
    """ranked, reordered so its first `count` meals share no more than half with any declined plan.

    A meal past that cap stays in front when the best meal still under the cap scores at least
    OVERLAP_SCORE_GAP worse, up to OVERLAP_EXCEPTIONS times. Those exceptions don't use up the
    cap. The rest stay behind in ranked order, so a small pool still fills a plan.
    """
    limit = (count - 1) // 2
    fresh: list[dict] = []
    exception_ids: set[int] = set()
    pending = list(ranked)

    def score_of(meal: dict) -> float:
        return meal.get("score", 0.0)

    def under_cap(meal: dict) -> bool:
        ids = {m["id"] for m in fresh if m["id"] not in exception_ids} | {meal["id"]}
        return all(len(ids & plan) <= limit for plan in declined)

    while pending and len(fresh) < count:
        cap_ok = [meal for meal in pending if under_cap(meal)]
        if not cap_ok:
            break
        nxt = cap_ok[0]
        best_ok = max(cap_ok, key=score_of)
        breakers = []
        if len(exception_ids) < OVERLAP_EXCEPTIONS:
            breakers = [
                meal for meal in pending
                if not under_cap(meal) and score_of(meal) - score_of(best_ok) >= OVERLAP_SCORE_GAP
            ]
        if breakers:
            meal = max(breakers, key=score_of)
            exception_ids.add(meal["id"])
        else:
            meal = nxt
        fresh.append(meal)
        pending.remove(meal)
    return fresh + pending


# Meals in this many of the latest suggested plans rank lower in the next one.
RECENT_PLANS = 3


def recent_suggestions(history: list[dict], plans: int = RECENT_PLANS) -> dict[int, int]:
    """How many of the latest suggested plans each meal was in, approved or not."""
    counts: dict[int, int] = {}
    for plan in [h for h in history if h.get("suggested_recipe_ids")][-plans:]:
        for rid in set(plan["suggested_recipe_ids"]):
            counts[int(rid)] = counts.get(int(rid), 0) + 1
    return counts


def suggestion_penalties(
    history: list[dict], weights: SuggestionWeights = DEFAULT_WEIGHTS,
) -> dict[int, float]:
    """Targeted swaps lower rank, more so in approved plans, and so does each decline of a meal
    past the first few with no approval since. One decline doesn't: see held_back."""
    penalties: dict[int, float] = {}
    declines: dict[int, int] = {}

    def lower(rid: int, by: float) -> None:
        penalties[rid] = max(-weights.context_penalty_cap, penalties.get(rid, 0.0) + by)

    for plan in history:
        decision = plan.get("decision")
        for rid in {c["from"] for c in plan.get("changes", [])}:
            lower(int(rid), weights.approved_swap_penalty if decision == "approve" else weights.swap_penalty)
        for rid in {int(rid) for rid in plan.get("suggested_recipe_ids", [])}:
            if decision == "approve":
                declines.pop(rid, None)
                penalties[rid] = min(0.0, penalties.get(rid, 0.0) + weights.approval_recovery)
            elif decision == "decline":
                declines[rid] = declines.get(rid, 0) + 1
                if declines[rid] > weights.free_declines:
                    lower(rid, weights.repeat_decline_penalty)
    return penalties
