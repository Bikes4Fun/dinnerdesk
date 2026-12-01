"""Private editing workspace for recipes that are not ready for the catalog."""
import base64
import hashlib
import json
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.assets import catalog_dir
from app.db.catalog import _db_content, _db_tags, _steps_from_json, catalog_photos, parse_servings, with_photo
from app.deps import AdminDep, DbDep
from app.domain.offering import Offering
from app.domain.photo_uploads import draft_photo_bytes
from app.domain.recipe_normalize import RecipeNormalizer
from app.domain.recipe_photos import usable_photo

router = APIRouter(prefix="/admin/recipe-drafts")


class DraftPut(BaseModel):
    revision: int = Field(ge=0)
    name: str = Field(min_length=1, max_length=200)
    servings: int = Field(ge=1, le=50)
    cooking_minutes: int | None = Field(default=None, ge=0, le=1440)
    ingredients: list[dict]
    instructions: list[dict]
    tags: list[str]
    instructions_copied_from_third_party: bool
    photo_data: str | None = Field(default=None, max_length=7_000_000)


def _private(data: dict) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


def _file_recipes(key: str | None = None):
    root = (catalog_dir() / "recipes").resolve()
    for path in sorted(root.rglob("*.json"), key=lambda p: (len(p.parts), p)):
        if not path.resolve().is_relative_to(root):
            continue
        relative = path.relative_to(root)
        draft_key = "file-" + hashlib.sha256(relative.as_posix().encode()).hexdigest()
        if key is not None and key != draft_key:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("name"), str) or not data["name"].strip():
            continue
        yield draft_key, {**data, "slug": str(data.get("slug") or data.get("id") or path.stem)}


def _reasons(data: dict, has_photo: bool) -> list[str]:
    reasons = []
    if data.get("retired"):
        reasons.append("Hidden from everyone")
    if data.get("manual_coming_soon") or data.get("coming_soon"):
        reasons.append("Coming soon")
    if data.get("instructions_copied_from_third_party") is not False:
        reasons.append("Needs rewrite")
    if not data.get("instructions") or not data.get("ingredients"):
        reasons.append("Incomplete")
    if not has_photo:
        reasons.append("Needs photo")
    if Offering.withheld(data.get("name") or "", data.get("tags")):
        reasons.append("Outside the public catalog")
    return reasons


@router.get("")
def list_recipe_drafts(_admin=AdminDep, db=DbDep):
    photos = catalog_photos()
    entries = {}
    files = {}
    editable_slugs = set()
    for row in db.execute(
        """SELECT r.id, r.slug, r.name, r.provenance_json, r.photo_path, r.instructions_json,
                  EXISTS (SELECT 1 FROM recipe_ingredients ri WHERE ri.recipe_id = r.id) AS has_ingredients
           FROM recipes r WHERE r.household_id IS NULL"""
    ):
        flags = json.loads(row["provenance_json"] or "{}")
        data = {**flags, "name": row["name"], "instructions": json.loads(row["instructions_json"] or "[]"),
                "ingredients": row["has_ingredients"]}
        reasons = _reasons(data, bool(usable_photo(row["photo_path"])))
        if not reasons:
            continue
        item = {"name": row["name"], "reasons": reasons}
        key = f"catalog-{row['id']}"
        if (flags.get("retired") or flags.get("manual_coming_soon")) and not (
            flags.get("coming_soon") or Offering.withheld(row["name"])
        ):
            entries[key] = {**item, "recipe_id": row["id"]}
            editable_slugs.add(row["slug"])
        else:
            files[row["slug"]] = (key, item)
    sources = {}
    for key, data in _file_recipes():
        slug = data["slug"]
        if slug in editable_slugs:
            continue
        prior = sources.get(slug)
        # The top-level Coming soon stub may have an archived original with steps to rewrite.
        if prior is None or (not prior[1].get("instructions") and data.get("instructions")):
            sources[slug] = (key, data)
    for slug, (key, data) in sources.items():
        reasons = _reasons(data, bool(with_photo(data, photos).get("photo_path")))
        if slug in files:
            _, item = files.pop(slug)
            reasons = list(dict.fromkeys(reasons + item["reasons"]))
        if reasons:
            entries[key] = {"name": data["name"], "reasons": reasons}
    entries.update(files.values())
    for row in db.execute("SELECT key, data_json, photo IS NOT NULL AS has_photo FROM recipe_drafts"):
        data = json.loads(row["data_json"])
        entries[row["key"]] = {
            "name": data["name"],
            "reasons": _reasons(data, row["has_photo"] or bool(data.get("photo_path"))) or ["Draft"],
        }
    return _private({"drafts": [{"key": k, **v} for k, v in sorted(
        entries.items(), key=lambda entry: entry[1]["name"].casefold())]})


def _source_draft(key: str, db) -> dict:
    source = next((data for _, data in _file_recipes(key)), None) if key.startswith("file-") else None
    if key.startswith("catalog-") and key[8:].isdigit() and len(key[8:]) <= 10:
        row = db.execute(
            "SELECT * FROM recipes WHERE id = ? AND household_id IS NULL", (int(key[8:]),),
        ).fetchone()
        if row:
            flags = json.loads(row["provenance_json"] or "{}")
            data = {
                **_db_content(db, row), **flags, "tags": _db_tags(db, row["id"]),
                "source_url": row["source_url"], "photo_path": usable_photo(row["photo_path"]),
            }
            if _reasons(data, bool(data["photo_path"])):
                data["instructions"] = _steps_from_json(data)
                return data
    if source is None:
        raise HTTPException(404, "Recipe draft not found.")
    source = RecipeNormalizer.normalize(source)[0]
    source = with_photo(source, catalog_photos())
    try:
        source["servings"] = min(parse_servings(source.get("servings")), 50)
    except ValueError:
        source["servings"] = 4
    source["instructions"] = _steps_from_json(source)
    source["instructions_copied_from_third_party"] = source.get("instructions_copied_from_third_party") is not False
    return source


@router.get("/{key}")
def get_recipe_draft(key: str, _admin=AdminDep, db=DbDep):
    row = db.execute("SELECT * FROM recipe_drafts WHERE key = ?", (key,)).fetchone()
    if not row:
        return _private({**_source_draft(key, db), "key": key, "revision": 0})
    data = json.loads(row["data_json"])
    if row["photo"] is not None:
        data["photo_data"] = "data:image/jpeg;base64," + base64.b64encode(row["photo"]).decode("ascii")
    return _private({**data, "key": key, "revision": row["revision"]})


@router.put("/{key}")
def save_recipe_draft(key: str, body: DraftPut, _admin=AdminDep, db=DbDep):
    if not body.name.strip():
        raise HTTPException(400, "Enter a recipe name.")
    if key == "new":
        key = "draft-" + uuid4().hex
        source = {}
    else:
        row = db.execute("SELECT data_json FROM recipe_drafts WHERE key = ?", (key,)).fetchone()
        source = json.loads(row["data_json"]) if row else _source_draft(key, db)
    data = {**source, **body.model_dump(exclude={"revision", "photo_data"}), "name": body.name.strip()}
    if body.photo_data is not None:
        data["photo_path"] = ""
    photo = draft_photo_bytes(body.photo_data) if body.photo_data else None
    if body.revision == 0:
        saved = db.execute(
            "INSERT INTO recipe_drafts (key, data_json, photo) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO NOTHING RETURNING revision", (key, json.dumps(data), photo),
        ).fetchone()
    else:
        saved = db.execute(
            """UPDATE recipe_drafts SET data_json = ?, photo = CASE WHEN ? THEN photo ELSE ? END,
               revision = revision + 1 WHERE key = ? AND revision = ? RETURNING revision""",
            (json.dumps(data), body.photo_data is None, photo, key, body.revision),
        ).fetchone()
    if not saved:
        raise HTTPException(409, "This draft changed since you opened it. Reopen it before saving again.")
    db.commit()
    return _private({"key": key, "revision": saved["revision"]})
