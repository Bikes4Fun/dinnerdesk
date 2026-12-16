"""Preview and apply an invite under the same membership and preference locks."""
import hashlib
import json
import uuid

from app.auth import AuthError, now
from app.domain.diet_filter import clean_filters, fold_profiles
from app.domain.taste_rank import learn
from app.domain.recipe_identity import archive_id
from app.taste_lab import lab_profiles, snapshots_for_accounts, taste


def _filters(prefs, snapshots):
    filters = clean_filters(prefs.get("filters"))
    if not filters.get("lab_folded"):
        filters = fold_profiles(filters, lab_profiles(snapshots))
        filters["lab_folded"] = True
    return filters


def _names(db, ids):
    if not ids:
        return []
    return [dict(r) for r in db.execute(
        "SELECT id, name FROM recipes WHERE id = ANY(?) ORDER BY name, id", (sorted(ids),))]


def _passed_names(db, personal, household):
    # Older Taste Lab votes use archive IDs. Limit previews to public catalog titles.
    if not (personal.passed or household.passed):
        return []
    names = []
    mine = personal.liked | personal.plan_liked
    theirs = household.liked | household.plan_liked
    for row in db.execute("SELECT id, slug, source_url, name FROM recipes WHERE household_id IS NULL"):
        keys = {str(row["id"]), archive_id(row)}
        if (keys & mine and keys & household.passed) or (keys & theirs and keys & personal.passed):
            names.append(row["name"])
    return sorted(names)


def review(db, user, invite, choices=None):
    old, new = user["household_id"], invite["household_id"]
    uid = str(user["id"])
    homes = {r["id"]: json.loads(r["prefs_json"]) for r in db.execute(
        "SELECT id, prefs_json FROM households WHERE id IN (?, ?) ORDER BY id FOR UPDATE", (old, new))}
    solo = not db.execute("SELECT 1 FROM users WHERE household_id = ? AND id <> ?", (old, user["id"])).fetchone()
    accounts = [str(r["id"]) for r in db.execute("SELECT id FROM users WHERE household_id = ?", (new,))]
    theirs = snapshots_for_accounts([*accounts, f"guest:{new}"])
    mine = snapshots_for_accounts([uid, f"guest:{old}"] if solo else [uid])
    current = _filters(homes[new], theirs)
    incoming = _filters(homes[old], mine) if solo else current
    combined = fold_profiles(current, [{**incoming, "dislikes": incoming["avoids"]}]) if solo else current

    conflicts = set()
    ratings = []
    if solo:
        conflicts = {r["recipe_id"] for r in db.execute("""
            SELECT f.recipe_id FROM household_favorites f JOIN household_hidden_recipes h USING(recipe_id)
            WHERE (f.household_id = ? AND h.household_id = ?) OR
                  (f.household_id = ? AND h.household_id = ?)""", (old, new, new, old))}
        ratings = [{"recipe_ids": [r["recipe_id"]], "verdict": "up" if r["rating"] > 0 else "down"}
                   for r in db.execute("SELECT recipe_id, rating FROM household_meal_ratings WHERE household_id = ?", (old,))]
    # After transfer guest and account swipes form one chronological voting history.
    personal = learn([{**s, "account_id": uid} for s in mine] + [{"account_id": uid, "plans": ratings}], [])
    household = learn(theirs, [])
    preview = {
        "name": invite["household_name"], "solo": solo,
        "suggested": ", ".join(combined["diets"]), "current": ", ".join(current["diets"]),
        "different": set(current["diets"]) != set(incoming["diets"]),
        "hidden": _names(db, conflicts),
        "passed": _passed_names(db, personal, household),
        "summary": (
            "Your allergies and avoided foods will be added. Your hearts, To try, recipes and pantry "
            "will be combined. Your plans and grocery lists will move to history. Everyone can see and "
            "change the combined kitchen."
            if solo else
            "Your shared kitchen, including its filters and recipes, stays with the other members. "
            "Check your allergies in the new household before planning meals."
        ) + " Your Taste Lab history follows you.",
    }
    if preview["different"]:
        preview["summary"] += (
            f" Your diet is {', '.join(incoming['diets'])}. "
            f"Their diet is {preview['current']}."
        )
    if solo:
        restrictions = incoming["allergens"] + incoming["avoids"]
        if restrictions:
            preview["summary"] += " Restrictions you’re bringing: " + ", ".join(restrictions) + "."
    version = json.dumps([uid, old, new, preview], sort_keys=True)
    preview["revision"] = hashlib.sha256(version.encode()).hexdigest()
    if choices is None:
        return preview
    if choices.revision != preview["revision"] or not set(choices.restore) <= conflicts:
        raise AuthError("review_required")

    if choices.keep:
        combined["diets"] = current["diets"]
    added = [word for key in ("allergens", "avoids", "diets") for word in combined[key] if word not in current[key]]
    note = f'{user["email"]} joined.'
    if added:
        note += " Added to your filters: " + ", ".join(added) + "."
    if solo:
        _transfer(db, old, new, uid, ratings, choices.restore)
        note += " Their kitchen was combined with yours. Check existing plans for new restrictions."
    homes[new].update(filters=combined, join_note=note)
    db.execute("UPDATE households SET prefs_json = ? WHERE id = ?", (json.dumps(homes[new]), new))


def _transfer(db, old, new, uid, ratings, restore):
    from app.routes import _copy_recipe

    # Materialize the joiner's displayed version before moving any of its dependencies.
    for row in db.execute("""SELECT r.* FROM recipes r
            JOIN household_recipe_edits a ON a.recipe_id = r.id
            JOIN household_recipe_edits b ON b.recipe_id = r.id
            WHERE a.household_id = ? AND b.household_id = ?""", (old, new)).fetchall():
        _copy_recipe(db, row, old)
        db.execute("DELETE FROM household_recipe_edits WHERE household_id = ? AND recipe_id = ?", (old, row["id"]))
    for table in ("recipes", "household_recipe_edits", "household_overrides", "pantry_items",
                  "recipe_submissions", "plan_reports", "ingredient_reports", "recipe_reports", "feedback"):
        db.execute(f"UPDATE {table} SET household_id = ? WHERE household_id = ?", (new, old))
    for table in ("household_favorites", "household_try_later", "household_hidden_recipes"):
        db.execute(f"""INSERT INTO {table} (household_id, recipe_id, created_at)
            SELECT ?, recipe_id, created_at FROM {table} WHERE household_id = ? ON CONFLICT DO NOTHING""", (new, old))
    # Keep host settings where a step or grocery item already has a preference.
    db.execute("""UPDATE prep_step_feedback a SET household_id = ?
        WHERE a.household_id = ? AND NOT EXISTS (
            SELECT 1 FROM prep_step_feedback b WHERE b.household_id = ?
            AND b.recipe_id = a.recipe_id AND b.step_key = a.step_key)""", (new, old, new))
    db.execute("""UPDATE grocery_places a SET household_id = ?
        WHERE a.household_id = ? AND NOT EXISTS (
            SELECT 1 FROM grocery_places b WHERE b.household_id = ? AND b.name = a.name)""", (new, old, new))
    for rid in restore:
        db.execute("DELETE FROM household_hidden_recipes WHERE household_id = ? AND recipe_id = ?", (new, rid))
    db.execute("""UPDATE plans SET household_id = ?,
        status = CASE WHEN status IN ('active', 'suggested') THEN 'history' ELSE status END
        WHERE household_id = ?""", (new, old))
    db.execute("UPDATE privacy_agreements SET household_id = ? WHERE user_id = ?", (new, int(uid)))
    db.execute("UPDATE taste_people SET account_id = ? WHERE account_id = ?", (uid, f"guest:{old}"))
    if ratings:
        # A personal plan vote follows the member and doesn't overwrite another household's rating.
        pid = taste().account_person(db, uid)
        sid, ts = str(uuid.uuid4()), now()
        db.execute("INSERT INTO taste_sessions (id, person_id, created_at, updated_at) VALUES (?, ?, ?, ?)",
                   (sid, pid, ts, ts))
        db.execute("INSERT INTO taste_events (session_id, t, kind, body) VALUES (?, ?, 'snapshot', ?)",
                   (sid, ts, json.dumps({"id": sid, "plans": ratings})))
        db.execute("DELETE FROM household_meal_ratings WHERE household_id = ?", (old,))
