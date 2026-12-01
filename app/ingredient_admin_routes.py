"""Manual editing of shared ingredient choices."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db.catalog import public_recipe_sql
from app.db.database import transaction
from app.db.ingredient_catalog import PublicIngredients, catalog_key, save_ingredient_edit
from app.deps import AdminDep, DbDep
from app.domain.ingredients import pantry_key

router = APIRouter(prefix="/admin/ingredients")


class IngredientEdit(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    zone: Literal["produce", "fridge", "freezer", "dry", "spices"]


class IngredientCombine(BaseModel):
    target_key: str = Field(min_length=1, max_length=150)


def _inventory(db, catalog):
    public_sql, args = public_recipe_sql("r")
    rows = db.execute(
        f"""SELECT DISTINCT i.canonical_name FROM ingredients i
           JOIN recipe_ingredients ri ON ri.ingredient_id = i.id
           JOIN recipes r ON r.id = ri.recipe_id
           WHERE r.household_id IS NULL AND {public_sql} ORDER BY i.canonical_name""",
        args,
    )
    return catalog.admin_items([row["canonical_name"] for row in rows])


def _require(items, key):
    if key not in items:
        raise HTTPException(404, "Ingredient not found in the public list.")
    return items[key]


@router.get("")
def list_public_ingredients(_admin=AdminDep, db=DbDep):
    items = _inventory(db, PublicIngredients(db))
    return {"items": sorted(items.values(), key=lambda row: row["name"].casefold())}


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
        if key != original_key and (key in items or catalog.target(name)):
            raise HTTPException(409, "That ingredient already exists. Use Combine to join the entries.")
        save_ingredient_edit(db, key, name, body.zone)
        if original and original_key != key:
            save_ingredient_edit(db, original_key, original["name"], None, key)
    return {"key": key, "name": name, "zone": body.zone}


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
    if key == body.target_key:
        raise HTTPException(400, "Choose a different ingredient to keep.")
    with transaction(db):
        db.execute("LOCK TABLE public_ingredient_edits IN SHARE ROW EXCLUSIVE MODE")
        items = _inventory(db, PublicIngredients(db))
        source = _require(items, key)
        target = _require(items, body.target_key)
        save_ingredient_edit(db, target["key"], target["name"], target["zone"])
        save_ingredient_edit(db, key, source["name"], None, target["key"])
    return {"ok": True}
