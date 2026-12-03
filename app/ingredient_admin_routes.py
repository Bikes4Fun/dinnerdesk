"""Manual editing of shared ingredient choices."""
from collections import Counter
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db.catalog import public_recipe_sql
from app.db.database import transaction
from app.db.ingredient_catalog import PublicIngredients, catalog_key, save_ingredient_edit
from app.deps import AdminDep, DbDep
from app.domain.grocery import IngredientQuantityTypes, combine_quantities
from app.domain.ingredient_review import preparation_variant_key
from app.domain.ingredients import pantry_key

router = APIRouter(prefix="/admin/ingredients")


class IngredientEdit(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    zone: Literal["produce", "fridge", "freezer", "dry", "spices"]
    quantity_type: str = Field(default="", max_length=40)


class IngredientCombine(BaseModel):
    target_key: str = Field(min_length=1, max_length=150)
    source_keys: list[str] = Field(default_factory=list)


def _public_recipe_rows(db):
    public_sql, args = public_recipe_sql("r")
    return db.execute(
        f"""SELECT r.id AS recipe_id, r.name AS recipe_name, i.canonical_name, ri.quantity
           FROM ingredients i
           JOIN recipe_ingredients ri ON ri.ingredient_id = i.id
           JOIN recipes r ON r.id = ri.recipe_id
           WHERE r.household_id IS NULL AND {public_sql}
           ORDER BY r.name, r.id, ri.sort""",
        args,
    ).fetchall()


def _inventory(db, catalog):
    rows = _public_recipe_rows(db)
    return catalog.admin_items([row["canonical_name"] for row in rows])


def _require(items, key):
    if key not in items:
        raise HTTPException(404, "Ingredient not found in the public list.")
    return items[key]


@router.get("")
def list_public_ingredients(_admin=AdminDep, db=DbDep):
    catalog = PublicIngredients(db)
    rows = _public_recipe_rows(db)
    items = catalog.admin_items([row["canonical_name"] for row in rows])
    recipes_by_key: dict[str, dict[int, dict]] = {}
    quantities_by_key: dict[str, list[str]] = {}
    for row in rows:
        name = row["canonical_name"]
        key = catalog_key(catalog.target(name) or name)
        if key not in items:
            continue
        qty = (row["quantity"] or "").strip()
        if qty:
            quantities_by_key.setdefault(key, []).append(qty)
        by_recipe = recipes_by_key.setdefault(key, {})
        rid = int(row["recipe_id"])
        existing = by_recipe.get(rid)
        if existing is None:
            by_recipe[rid] = {"id": rid, "name": row["recipe_name"], "quantity": qty}
        elif qty:
            prev = existing["quantity"]
            existing["quantity"] = combine_quantities([prev, qty] if prev else [qty])

    review_keys = {key: preparation_variant_key(item["name"]) for key, item in items.items()}
    review_counts = Counter(review_keys.values())
    out = []
    for item in items.values():
        key = item["key"]
        recipes = sorted(recipes_by_key.get(key, {}).values(), key=lambda r: (r["name"].casefold(), r["id"]))
        suggested = IngredientQuantityTypes.suggest(
            item["name"], item["zone"], quantities_by_key.get(key, [])
        )
        out.append({
            **item,
            "duplicate_group": review_keys[key] if review_counts[review_keys[key]] > 1 else "",
            "quantity_type": item.get("quantity_type") or "",
            "suggested_quantity_type": suggested,
            "recipes": recipes,
        })
    return {
        "items": sorted(out, key=lambda row: row["name"].casefold()),
        "quantity_types": [{"value": v, "label": l} for v, l in IngredientQuantityTypes.CHOICES],
    }


def _save(db, body, original_key=None):
    name = pantry_key(body.name)
    key = catalog_key(name)
    if not key:
        raise HTTPException(400, "Enter an ingredient name.")
    with transaction(db):
        db.execute("LOCK TABLE public_ingredient_edits IN SHARE ROW EXCLUSIVE MODE")
        catalog = PublicIngredients(db)
        items = _inventory(db, catalog)
        original = _require(items, original_key) if original_key is not None else None
        target_name = catalog.target(name)
        if key != original_key and (
            key in items or (target_name and catalog_key(target_name) != original_key)
        ):
            raise HTTPException(409, "That ingredient already exists. Use Combine to join the entries.")
        if "quantity_type" in body.model_fields_set:
            qty_type = IngredientQuantityTypes.normalize(body.quantity_type)
        else:
            qty_type = original.get("quantity_type", "") if original else ""
        save_ingredient_edit(db, key, name, body.zone, quantity_type=qty_type)
        if original and original_key != key:
            save_ingredient_edit(db, original_key, original["name"], None, key)
    return {"key": key, "name": name, "zone": body.zone, "quantity_type": qty_type}


@router.post("")
def add_public_ingredient(body: IngredientEdit, _admin=AdminDep, db=DbDep):
    return _save(db, body)


@router.put("")
def update_public_ingredient(key: str, body: IngredientEdit, _admin=AdminDep, db=DbDep):
    return _save(db, body, original_key=key)


@router.delete("")
def remove_public_ingredient(key: str, _admin=AdminDep, db=DbDep):
    with transaction(db):
        db.execute("LOCK TABLE public_ingredient_edits IN SHARE ROW EXCLUSIVE MODE")
        item = _require(_inventory(db, PublicIngredients(db)), key)
        save_ingredient_edit(db, key, item["name"], None)
    return {"ok": True}


@router.post("/combine")
def combine_public_ingredients(key: str, body: IngredientCombine, _admin=AdminDep, db=DbDep):
    source_keys = list(dict.fromkeys([key, *body.source_keys]))
    if body.target_key in source_keys:
        raise HTTPException(400, "Choose a different ingredient to keep.")
    with transaction(db):
        db.execute("LOCK TABLE public_ingredient_edits IN SHARE ROW EXCLUSIVE MODE")
        items = _inventory(db, PublicIngredients(db))
        sources = [_require(items, source_key) for source_key in source_keys]
        target = _require(items, body.target_key)
        qty_type = target["quantity_type"] or next(
            (source["quantity_type"] for source in sources if source["quantity_type"]), ""
        )
        save_ingredient_edit(db, target["key"], target["name"], target["zone"], quantity_type=qty_type)
        for source in sources:
            save_ingredient_edit(db, source["key"], source["name"], None, target["key"])
    return {"ok": True}
