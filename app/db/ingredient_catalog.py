"""The shared grocery and pantry list, with persistent admin edits."""
from functools import cached_property

from app.db.seed import pantry_catalog
from app.domain.grocery import IngredientQuantityTypes, coerce_qty_name
from app.domain.ingredients import zone_for
from app.domain.pantry_catalog import ingredient_name, item_key


def catalog_key(name: str) -> str:
    return item_key(ingredient_name(name))


def ingredient_edits(db) -> dict:
    return {r["key"]: dict(r) for r in db.execute("SELECT * FROM public_ingredient_edits")}


def _replacement(edits, key: str) -> str | None:
    edit = edits.get(key)
    if not edit or edit["target_key"] is None:
        return None
    seen = {key}
    while edit["target_key"] is not None:
        next_key = edit["target_key"]
        if next_key in seen or next_key not in edits:
            return None
        seen.add(next_key)
        edit = edits[next_key]
    return edit["name"]


def public_ingredient_aliases(db) -> dict[str, str]:
    edits = ingredient_edits(db)
    return {
        ingredient_name(edit["name"]): ingredient_name(_replacement(edits, key))
        for key, edit in edits.items() if edit["target_key"] is not None
    }


class PublicIngredients:
    def __init__(self, db):
        self.edits = ingredient_edits(db)

    @cached_property
    def items(self) -> dict:
        items = {}
        for name, zone in pantry_catalog():
            key = catalog_key(name)
            items[key] = {"key": key, "name": name, "zone": zone, "quantity_type": ""}
        for key, edit in self.edits.items():
            if edit["zone"] is not None:
                items[key] = {
                    "key": edit["key"],
                    "name": edit["name"],
                    "zone": edit["zone"],
                    "quantity_type": edit.get("quantity_type") or "",
                }
            else:
                items.pop(key, None)
        return items

    def target(self, name: str) -> str | None:
        """An explicitly combined or renamed name, including chains of admin edits."""
        return _replacement(self.edits, catalog_key(name))

    def match(self, name: str) -> dict | None:
        return self.items.get(catalog_key(self.target(name) or name))

    def edited_name(self, name: str) -> str:
        if not self.edits:
            return ""
        edit = self.edits.get(catalog_key(self.target(name) or name))
        return edit["name"] if edit and edit["zone"] is not None else ""

    def admin_items(self, recipe_names: list[str]) -> dict:
        items = self.items.copy()
        for name in recipe_names:
            key = catalog_key(name)
            if key and key not in self.edits and key not in items:
                items[key] = {"key": key, "name": name, "zone": zone_for(name), "quantity_type": ""}
        return items

    def quantity_review_flags(self, db) -> list[dict]:
        """Find live catalog recipe measurements that differ from explicitly saved types."""
        if not any(edit["zone"] is not None and edit["quantity_type"] for edit in self.edits.values()):
            return []
        flags = []
        seen = set()
        for row in db.execute(
            """SELECT r.id, r.name, r.source_url, i.canonical_name, ri.quantity, ri.unit
               FROM recipes r JOIN recipe_ingredients ri ON ri.recipe_id = r.id
               JOIN ingredients i ON i.id = ri.ingredient_id
               WHERE r.household_id IS NULL
               ORDER BY r.name, r.id, ri.sort"""
        ):
            quantity = " ".join(filter(None, (row["quantity"], row["unit"]))).strip()
            item = self.match(row["canonical_name"])
            if item is None:
                quantity, name = coerce_qty_name(quantity, row["canonical_name"])
                item = self.match(name)
            expected = item["quantity_type"] if item else ""
            if not expected or IngredientQuantityTypes.matches(quantity, expected):
                continue
            key = (row["id"], item["key"], quantity)
            if key in seen:
                continue
            seen.add(key)
            actual = f'“{quantity}”' if quantity else "no measurement"
            flags.append({
                "recipe_id": row["id"],
                "name": row["name"],
                "source": "Catalog",
                "source_url": row["source_url"],
                "raw": quantity,
                "ingredient_name": item["name"],
                "reason": "Ingredient measurement mismatch",
                "note": f'{item["name"]} uses {actual}. The catalog unit is {expected}.',
            })
        return flags


def save_ingredient_edit(
    db,
    key: str,
    name: str,
    zone: str | None,
    target: str | None = None,
    quantity_type: str = "",
) -> None:
    db.execute(
        """INSERT INTO public_ingredient_edits (key, name, zone, target_key, quantity_type)
           VALUES (?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE
           SET name = excluded.name, zone = excluded.zone, target_key = excluded.target_key,
               quantity_type = excluded.quantity_type""",
        (key, name, zone, target, quantity_type),
    )
