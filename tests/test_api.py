import json

import pytest
from pathlib import Path

from fastapi.testclient import TestClient

from app.db.database import connect, init_db, now
from app.main import create_app


def _seed(path: Path) -> None:
    db = connect()
    init_db(db)
    ts = now()
    db.execute(
        "INSERT INTO households (id, name, prefs_json, created_at) VALUES (2, 'Other', '{}', ?)",
        (ts,),
    )
    db.execute(
        """INSERT INTO recipes (
            household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json,
            photo_path, created_at, updated_at
        ) VALUES (NULL, 'soup', 'Soup', 4, 20, '[]', '[]', '',
            '{"instructions_copied_from_third_party": false}', 'food/soup.jpg', ?, ?)""",
        (ts, ts),
    )
    db.execute(
        """INSERT INTO recipes (
            household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json,
            photo_path, created_at, updated_at
        ) VALUES (2, 'secret', 'Secret stew', 2, 10, '[]', '[]', '', '{}', '', ?, ?)""",
        (ts, ts),
    )
    db.execute(
        "INSERT INTO ingredients (canonical_name, aliases_json, aisle) VALUES ('onion', '[]', 'produce')"
    )
    db.execute(
        "INSERT INTO pantry_items (household_id, ingredient_id, name, have, never_shop, zone) VALUES (2, 1, 'hidden salt', 1, 0, 'dry')"
    )
    db.execute(
        "INSERT INTO plans (household_id, start_date, days, title, created_at) VALUES (2, date('now'), 7, 'Theirs', ?)",
        (ts,),
    )
    db.execute(
        """INSERT INTO grocery_lines (
            plan_id, ingredient_id, quantity, aisle, checked, from_pantry,
            never_shop, custom_text, source_slots_json
        ) VALUES (1, 1, '1', 'produce', 0, 0, 0, 'hidden line', '[]')"""
    )
    # Seeded feature tests exercise Home through its explicit guest identity.
    import hashlib
    db.execute("INSERT INTO guest_sessions (token_hash, household_id, created_at) VALUES (?, 1, ?)",
               (hashlib.sha256(b"feature-test-guest").hexdigest(), ts))
    db.execute("SELECT setval(pg_get_serial_sequence('households', 'id'), (SELECT MAX(id) FROM households), true)")
    db.commit()
    db.close()


def _client(tmp_path: Path, admin: bool = True) -> TestClient:
    """Test client for the guest household. Recipe editing is admin-only, so by default these
    tests act as an admin; pass admin=False to check what everyone else gets."""
    _seed(tmp_path)
    app = create_app()
    if admin:
        from app.deps import optional_admin, require_admin
        app.dependency_overrides[require_admin] = lambda: {"email": "admin@example.test", "user_id": None}
        app.dependency_overrides[optional_admin] = lambda: {"email": "admin@example.test", "user_id": None}
    return TestClient(app, cookies={"dd_guest": "feature-test-guest"})


def test_only_admins_can_edit_recipes(tmp_path):
    with _client(tmp_path, admin=False) as client:
        assert client.patch("/api/recipes/1", json={"name": "Hacked soup"}).status_code == 403
        assert client.patch("/api/recipes/1", json={"as_copy": True, "name": "Copy"}).status_code == 403
        assert client.put("/api/recipes/1/dev-notes", json={"text": "hi"}).status_code == 403
        assert client.delete("/api/recipes/1/edit").status_code == 403
        assert client.put("/api/recipes/1/retired", json={"on": True}).status_code == 403
        assert client.get("/api/recipes/1").json()["name"] != "Hacked soup"


def test_only_admins_can_edit_recipes(tmp_path):
    with _client(tmp_path, admin=False) as client:
        assert client.patch("/api/recipes/1", json={"name": "Hacked soup"}).status_code == 403
        assert client.patch("/api/recipes/1", json={"as_copy": True, "name": "Copy"}).status_code == 403
        assert client.put("/api/recipes/1/dev-notes", json={"text": "hi"}).status_code == 403
        assert client.delete("/api/recipes/1/edit").status_code == 403
        assert client.put("/api/recipes/1/retired", json={"on": True}).status_code == 403
        assert client.get("/api/recipes/1").json()["name"] != "Hacked soup"


def test_grocery_preference_patch_preserves_concurrent_changes(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app import routes

    with _client(tmp_path) as client:
        assert client.get("/api/household").status_code == 200
        barrier = Barrier(2, timeout=5)
        lock = routes._lock_household_preferences

        def wait_then_lock(db, household_id):
            barrier.wait()
            return lock(db, household_id)

        monkeypatch.setattr(routes, "_lock_household_preferences", wait_then_lock)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(client.patch, "/api/household/grocery", json={"showMeals": True})
            second = pool.submit(client.patch, "/api/household/grocery", json={"hideChecked": False})
            assert first.result(timeout=10).status_code == 200
            assert second.result(timeout=10).status_code == 200
        assert client.get("/api/household").json()["prefs"]["grocery"] == {
            "showMeals": True, "hideChecked": False,
        }


def test_concurrent_aisle_replacements_only_accept_one_editor(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app import routes

    with _client(tmp_path) as client:
        initial = client.get("/api/household").json()["grocery_revisions"]
        lock = routes._lock_household_preferences
        barrier = Barrier(2, timeout=5)

        def wait_then_lock(db, household_id):
            barrier.wait()
            return lock(db, household_id)

        monkeypatch.setattr(routes, "_lock_household_preferences", wait_then_lock)

        def update(number):
            return client.patch("/api/household/grocery", json={
                "aisles": [{"id": "produce", "name": "Produce", "number": number}],
                "expected_revisions": {"aisles": initial["aisles"]},
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            saved, conflict = sorted(pool.map(update, ["5", "6"]), key=lambda result: result.status_code)
        assert (saved.status_code, conflict.status_code) == (200, 409)
        assert conflict.json()["household"] == saved.json() == client.get("/api/household").json()
        assert saved.json()["grocery_revisions"]["stores"] == initial["stores"]


def test_grocery_list_patch_checks_revision_and_clears_store_assignments(tmp_path, monkeypatch):
    from app import routes

    with _client(tmp_path) as client:
        stores = [{"id": "market", "name": "Market"}, {"id": "farm", "name": "Farm"}]
        saved = client.put("/api/household", json={"prefs": {"grocery": {"stores": stores}}}).json()
        household_id = saved["id"]
        plan_id = client.get("/api/plans/current").json()["id"]
        with connect() as db:
            db.execute("INSERT INTO grocery_places (household_id, name, store) VALUES (?, 'carrot', 'market')",
                       (household_id,))
            db.execute("INSERT INTO grocery_lines (plan_id, store) VALUES (?, 'market')", (plan_id,))
        patch = {"stores": stores[1:], "expected_revisions": {"stores": saved["grocery_revisions"]["stores"]}}
        assert client.patch("/api/household/grocery", json={"stores": []}).status_code == 422
        clear = routes._clear_removed_stores

        def fail_after_cleanup(db, hid, removed):
            clear(db, hid, removed)
            raise RuntimeError("interrupted grocery update")

        with monkeypatch.context() as changes:
            changes.setattr(routes, "_clear_removed_stores", fail_after_cleanup)
            with pytest.raises(RuntimeError, match="interrupted grocery update"):
                client.patch("/api/household/grocery", json=patch)
        assert client.get("/api/household").json() == saved
        with connect() as db:
            assert db.execute("SELECT store FROM grocery_places WHERE household_id = ?", (household_id,)).fetchone()[0] == "market"
            assert db.execute("SELECT store FROM grocery_lines WHERE plan_id = ?", (plan_id,)).fetchone()[0] == "market"

        response = client.patch("/api/household/grocery", json=patch)
        assert response.status_code == 200
        assert response.json()["prefs"]["grocery"]["stores"] == stores[1:]
        stale = client.patch("/api/household/grocery", json={**patch, "stores": stores, "showMeals": True})
        assert stale.status_code == 409
        assert stale.json()["household"] == response.json()
        assert client.get("/api/household").json() == response.json()
        with connect() as db:
            assert db.execute("SELECT store FROM grocery_places WHERE household_id = ?", (household_id,)).fetchone()["store"] == ""
            assert db.execute("SELECT store FROM grocery_lines WHERE plan_id = ?", (plan_id,)).fetchone()["store"] == ""


def test_household_cannot_see_other_household_pantry(tmp_path):
    with _client(tmp_path) as client:
        res = client.get("/api/pantry")
        assert res.status_code == 200
        names = [i["name"] for i in res.json()["items"]]
        assert "hidden salt" not in names


def test_household_cannot_see_other_household_recipe(tmp_path):
    with _client(tmp_path) as client:
        listed = client.get("/api/recipes")
        names = [r["name"] for r in listed.json()["recipes"]]
        assert "Soup" in names
        assert "Secret stew" not in names
        assert client.get("/api/recipes/2").status_code == 404


def test_cannot_patch_other_household_grocery(tmp_path):
    with _client(tmp_path) as client:
        res = client.patch("/api/grocery/lines/1", json={"checked": True})
        assert res.status_code == 404


def test_catalog_is_read_only_copy_on_write(tmp_path):
    with _client(tmp_path) as client:
        denied = client.delete("/api/recipes/1")
        assert denied.status_code == 403
        patched = client.patch("/api/recipes/1", json={"as_copy": True, "name": "Our soup"})
        assert patched.status_code == 200
        body = patched.json()
        assert body["id"] != 1
        assert body["catalog"] is False
        assert body["parent_recipe_id"] == 1
        assert body["name"] == "Our soup"
        original = client.get("/api/recipes/1").json()
        assert original["name"] == "Soup"
        assert original["catalog"] is True


def test_catalog_in_place_edit(tmp_path):
    with _client(tmp_path) as client:
        patched = client.patch(
            "/api/recipes/1",
            json={
                "name": "Soup (fixed)",
                "ingredients": [{"name": "onion", "quantity": "1"}],
                "instructions": [{"text": "Chop onion", "prep": True, "ings": ""}],
            },
        )
        assert patched.status_code == 200
        body = patched.json()
        assert body["id"] == 1
        assert body["catalog"] is True
        assert body["name"] == "Soup (fixed)"
        assert body["ingredients"][0]["name"] == "yellow onion"
        assert body["instructions"][0]["prep"] is True
        assert body["instructions"][0]["ings"] == ""
        db = connect()
        catalog = db.execute("SELECT name FROM recipes WHERE id = 1").fetchone()
        overlays = db.execute(
            "SELECT COUNT(*) AS c FROM household_recipe_edits WHERE recipe_id = 1"
        ).fetchone()["c"]
        db.close()
        assert catalog["name"] == "Soup (fixed)"
        assert overlays == 0
        shown = client.get("/api/recipes/1").json()
        assert shown["name"] == "Soup (fixed)"
        assert shown["edited"] is False
        other = TestClient(create_app())
        assert other.get("/api/recipes/1").json()["name"] == "Soup (fixed)"


def test_restore_overlay_keeps_favorite_and_id(tmp_path):
    with _client(tmp_path) as client:
        client.put("/api/recipes/1/favorite", json={"on": True})
        client.put("/api/recipes/1/hidden", json={"on": True})
        client.patch("/api/recipes/1", json={"name": "Kitchen soup"})
        assert client.delete("/api/recipes/1/edit").status_code == 404
        db = connect()
        db.execute(
            """INSERT INTO household_recipe_edits
               (household_id, recipe_id, name, ingredients_json, instructions_json, cookware_json, updated_at)
               VALUES (1, 1, 'Private soup', '[]', '[]', '[]', 'now')"""
        )
        db.commit()
        db.close()
        restored = client.delete("/api/recipes/1/edit")
        assert restored.status_code == 200
        body = restored.json()
        assert body["id"] == 1
        assert body["name"] == "Kitchen soup"
        assert body["catalog"] is True
        assert body["edited"] is False
        assert body["favorited"] is True
        assert body["hidden"] is True
        assert client.delete("/api/recipes/1/edit").status_code == 404


def test_catalog_publish_updates_original_keeps_overlay(tmp_path):
    from app.db.catalog import upsert_catalog_recipe

    with _client(tmp_path) as client:
        assert client.get("/api/recipes/1").json()["instructions_source"] is None
        client.patch("/api/recipes/1", json={"in_place": True, "name": "Kitchen soup"})
        db = connect()
        result = upsert_catalog_recipe(
            db,
            {
                "slug": "soup",
                "instructions_source": "dinnerdesk",
                "instructions_copied_from_third_party": False,
                "instructions_rewritten_from": "fictional-source",
                "name": "Published soup",
                "servings": 6,
                "cooking_minutes": 30,
                "instructions": [{"text": "Simmer", "prep": False}],
                "ingredients": [{"name": "onion", "quantity": "2"}],
                "photo_path": "food/soup.jpg",
            },
            {},
        )
        db.commit()
        overlays = db.execute(
            "SELECT COUNT(*) AS c FROM household_recipe_edits WHERE recipe_id = 1"
        ).fetchone()["c"]
        catalog = db.execute("SELECT name, photo_path, provenance_json FROM recipes WHERE id = 1").fetchone()
        db.close()
        assert result == "update"
        assert overlays == 0
        assert catalog["name"] == "Kitchen soup"
        assert catalog["photo_path"] == "food/soup.jpg"
        provenance = json.loads(catalog["provenance_json"])
        assert provenance["admin_content_edited"] is True
        assert "instructions_customized" not in provenance
        assert provenance["instructions_rewritten_from"] == "fictional-source"
        shown = client.get("/api/recipes/1").json()
        assert shown["instructions_source"] == "dinnerdesk"
        assert shown["instructions_copied_from_third_party"] is False
        assert "instructions_customized" not in shown
        assert shown["id"] == 1
        assert shown["name"] == "Kitchen soup"
        assert shown["edited"] is False
        assert shown["servings"] == 4


def test_copy_does_not_share_overlay(tmp_path):
    with _client(tmp_path) as client:
        copied = client.patch("/api/recipes/1", json={"as_copy": True, "name": "Our soup"})
        cid = copied.json()["id"]
        assert cid != 1
        client.patch(f"/api/recipes/{cid}", json={"name": "Our soup v2"})
        original = client.get("/api/recipes/1").json()
        assert original["name"] == "Soup"
        assert original["catalog"] is True
        ours = client.get(f"/api/recipes/{cid}").json()
        assert ours["name"] == "Our soup v2"
        assert ours["catalog"] is False
        db = connect()
        overlays = db.execute("SELECT recipe_id FROM household_recipe_edits").fetchall()
        kitchen = db.execute("SELECT name, household_id FROM recipes WHERE id = ?", (cid,)).fetchone()
        catalog = db.execute("SELECT name FROM recipes WHERE id = 1").fetchone()
        db.close()
        assert [r["recipe_id"] for r in overlays] == []
        assert kitchen["household_id"] is not None
        assert kitchen["name"] == "Our soup v2"
        assert catalog["name"] == "Soup"


def test_kitchen_owned_save_updates_row(tmp_path):
    with _client(tmp_path) as client:
        created = client.post(
            "/api/recipes",
            json={
                "name": "Blank stew",
                "servings": 3,
                "ingredients": [{"name": "onion", "quantity": "1"}],
                "instructions": [{"text": "Simmer", "ings": "1 onion", "prep": False}],
            },
        )
        assert created.status_code == 200
        rid = created.json()["id"]
        assert created.json()["catalog"] is False
        patched = client.patch(
            f"/api/recipes/{rid}",
            json={"name": "Blank stew v2", "instructions": [{"text": "Boil", "ings": "", "prep": True}]},
        )
        assert patched.status_code == 200
        body = patched.json()
        assert body["id"] == rid
        assert body["catalog"] is False
        assert body["name"] == "Blank stew v2"
        assert body["instructions"][0]["ings"] == ""
        assert body["instructions"][0]["prep"] is True
        assert client.delete(f"/api/recipes/{rid}/edit").status_code == 400
        db = connect()
        row = db.execute("SELECT name, household_id FROM recipes WHERE id = ?", (rid,)).fetchone()
        overlays = db.execute(
            "SELECT COUNT(*) AS c FROM household_recipe_edits WHERE recipe_id = ?", (rid,)
        ).fetchone()["c"]
        db.close()
        assert row["name"] == "Blank stew v2"
        assert row["household_id"] is not None
        assert overlays == 0


def test_overlay_changes_grocery_without_new_id(tmp_path):
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        pid = client.get("/api/plans/current").json()["id"]
        client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        before = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        assert any("onion" in x["name"] for x in before)
        patched = client.patch(
            "/api/recipes/1",
            json={"ingredients": [{"name": "lime", "quantity": "2"}]},
        )
        assert patched.json()["id"] == 1
        groc = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        names = [x["name"] for x in groc]
        assert any("lime" in n for n in names)
        assert not any("onion" in n for n in names)
        db = connect()
        catalog_name = db.execute("SELECT name FROM recipes WHERE id = 1").fetchone()["name"]
        catalog_ing = db.execute(
            """SELECT i.canonical_name FROM recipe_ingredients ri
               JOIN ingredients i ON i.id = ri.ingredient_id
               WHERE ri.recipe_id = 1"""
        ).fetchone()["canonical_name"]
        db.close()
        assert catalog_name == "Soup"
        assert "lime" in catalog_ing


def test_copy_leaves_plan_on_original(tmp_path):
    with _client(tmp_path) as client:
        pid = client.get("/api/plans/current").json()["id"]
        client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        copied = client.patch("/api/recipes/1", json={"as_copy": True, "name": "Our soup"})
        cid = copied.json()["id"]
        slots = client.get("/api/plans/current").json()["slots"]
        assert [s["recipe_id"] for s in slots] == [1]
        assert cid != 1


def test_copy_after_overlay_is_independent(tmp_path):
    with _client(tmp_path) as client:
        client.patch("/api/recipes/1", json={"name": "Kitchen soup"})
        copied = client.patch("/api/recipes/1", json={"as_copy": True, "name": "Our soup"})
        cid = copied.json()["id"]
        client.patch(f"/api/recipes/{cid}", json={"name": "Our soup v2"})
        original = client.get("/api/recipes/1").json()
        assert original["id"] == 1
        assert original["name"] == "Kitchen soup"
        assert original["catalog"] is True
        ours = client.get(f"/api/recipes/{cid}").json()
        assert ours["name"] == "Our soup v2"
        db = connect()
        catalog = db.execute("SELECT name FROM recipes WHERE id = 1").fetchone()["name"]
        db.close()
        assert catalog == "Kitchen soup"


def test_taste_catalog_uses_database_not_json_copy(tmp_path, monkeypatch):
    from app.domain import recipe_photos

    monkeypatch.setattr(recipe_photos, "USE", {"soup.jpg"})
    with _client(tmp_path) as client:
        db = connect()
        db.execute("UPDATE recipes SET photo_path = 'food/soup.jpg' WHERE id = 1")
        db.execute(
            """INSERT INTO recipe_ingredients
               (recipe_id, ingredient_id, quantity, unit, note, sort)
               VALUES (1, 1, '1', '', '', 0)"""
        )
        db.commit()
        db.close()
        res = client.get("/api/catalog")
        assert res.status_code == 200
        names = [r["name"] for r in res.json()["recipes"]]
        assert "Soup" in names
        assert "Secret stew" not in names
        soup = next(r for r in res.json()["recipes"] if r["name"] == "Soup")
        assert soup["recipe_id"] == 1
        assert soup["photo"] == "/food/soup.jpg"
        assert "onion" in soup["ingredients"]
        # Taste Lab shows the same household pool suggestions use.
        client.put("/api/household", json={"prefs": {"filters": {"avoids": ["onion"]}}})
        assert "Soup" not in [r["name"] for r in client.get("/api/catalog").json()["recipes"]]


def test_templates_list_families(tmp_path):
    with _client(tmp_path) as client:
        res = client.get("/api/templates")
        assert res.status_code == 200
        ids = [f["id"] for f in res.json()["families"]]
        assert "burrito_bowls" in ids
        assert "burgers" in ids


def test_get_recipe_does_not_copy(tmp_path):
    with _client(tmp_path) as client:
        db = connect()
        before = db.execute("SELECT COUNT(*) AS c FROM recipes").fetchone()["c"]
        db.close()
        assert client.get("/api/recipes/1").status_code == 200
        db = connect()
        after = db.execute("SELECT COUNT(*) AS c FROM recipes").fetchone()["c"]
        db.close()
        assert after == before


def test_in_place_keeps_step_newlines(tmp_path):
    text = "Mix:\n- garlic\n- lemon"
    with _client(tmp_path) as client:
        patched = client.patch(
            "/api/recipes/1",
            json={"in_place": True, "instructions": [{"text": text, "prep": False}]},
        )
        assert patched.status_code == 200
        assert patched.json()["instructions"][0]["text"] == text
        assert client.get("/api/recipes/1").json()["instructions"][0]["text"] == text


def test_can_mark_slot_cooked(tmp_path):
    with _client(tmp_path) as client:
        plan = client.get("/api/plans/current").json()
        saved = client.put(
            f"/api/plans/{plan['id']}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": None, "meal_type": "dinner", "servings": 4}]},
        )
        slot = saved.json()["slots"][0]
        assert slot["cooked"] is False
        patched = client.patch(f"/api/slots/{slot['id']}", json={"cooked": True})
        assert patched.status_code == 200
        assert patched.json()["cooked"] is True
        moved = client.put(
            f"/api/plans/{plan['id']}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 2, "meal_type": "dinner", "servings": 4}]},
        )
        assert moved.json()["slots"][0]["cooked"] is True
        assert moved.json()["slots"][0]["day_index"] == 2


def test_cannot_patch_other_household_slot(tmp_path):
    with _client(tmp_path) as client:
        db = connect()
        db.execute(
            """INSERT INTO plan_slots (plan_id, day_index, meal_type, recipe_id, servings, notes, sort, cooked)
               VALUES (1, NULL, 'dinner', 2, 2, '', 0, 0)"""
        )
        db.commit()
        slot_id = db.execute("SELECT id FROM plan_slots WHERE plan_id = 1").fetchone()[0]
        db.close()
        res = client.patch(f"/api/slots/{slot_id}", json={"cooked": True})
        assert res.status_code == 404


def test_try_later_does_not_copy_catalog(tmp_path):
    with _client(tmp_path) as client:
        on = client.put("/api/recipes/1/try", json={"on": True})
        assert on.status_code == 200
        assert on.json()["id"] == 1
        assert on.json()["to_try"] is True
        assert on.json()["catalog"] is True
        listed = client.get("/api/recipes").json()["recipes"]
        soup = next(r for r in listed if r["id"] == 1)
        assert soup["to_try"] is True
        off = client.put("/api/recipes/1/try", json={"on": False})
        assert off.json()["to_try"] is False


def test_favorite_does_not_copy_catalog(tmp_path):
    with _client(tmp_path) as client:
        on = client.put("/api/recipes/1/favorite", json={"on": True})
        assert on.status_code == 200
        assert on.json()["id"] == 1
        assert on.json()["favorited"] is True
        assert on.json()["catalog"] is True
        listed = client.get("/api/recipes").json()["recipes"]
        soup = next(r for r in listed if r["id"] == 1)
        assert soup["favorited"] is True
        off = client.put("/api/recipes/1/favorite", json={"on": False})
        assert off.json()["favorited"] is False


def test_hide_recipe_is_kitchen_only(tmp_path):
    with _client(tmp_path) as client:
        hid = client.put("/api/recipes/1/hidden", json={"on": True})
        assert hid.status_code == 200
        assert hid.json()["id"] == 1
        assert hid.json()["hidden"] is True
        assert hid.json()["catalog"] is True
        listed = client.get("/api/recipes").json()["recipes"]
        assert all(r["id"] != 1 for r in listed)
        still = client.get("/api/recipes/1")
        assert still.status_code == 200
        assert still.json()["name"] == "Soup"
        assert still.json()["catalog"] is True
        plan = client.get("/api/plans/current").json()
        saved = client.put(
            f"/api/plans/{plan['id']}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 0, "meal_type": "dinner", "servings": 4}]},
        )
        assert saved.status_code == 200
        assert saved.json()["slots"][0]["recipe_id"] == 1
        hidden_list = client.get("/api/recipes?hidden=true").json()["recipes"]
        assert [r["id"] for r in hidden_list] == [1]
        off = client.put("/api/recipes/1/hidden", json={"on": False})
        assert off.json()["hidden"] is False
        names = [r["name"] for r in client.get("/api/recipes").json()["recipes"]]
        assert "Soup" in names


def test_list_shows_kitchen_overlay_name(tmp_path):
    with _client(tmp_path) as client:
        client.patch("/api/recipes/1", json={"in_place": True, "name": "Kitchen soup"})
        listed = client.get("/api/recipes").json()["recipes"]
        soup = next(r for r in listed if r["id"] == 1)
        assert soup["name"] == "Kitchen soup"
        assert soup["catalog"] is True
        found = client.get("/api/recipes?q=Kitchen").json()["recipes"]
        assert any(r["id"] == 1 for r in found)
        missed = client.get("/api/recipes?q=DefinitelyNotSoup").json()["recipes"]
        assert all(r["id"] != 1 for r in missed)


def test_pantry_catalog_and_upsert(tmp_path):
    with _client(tmp_path) as client:
        catalog = client.get("/api/pantry/catalog")
        assert catalog.status_code == 200
        names = [i["name"] for i in catalog.json()["items"]]
        assert "salt" in names
        assert "sweet potatoes" in names
        assert "sweet potato" not in names
        assert "russet potatoes" in names
        assert "yellow potatoes" in names
        assert "red potatoes" in names
        assert "white potatoes" in names
        added = client.post("/api/pantry/items", json={"name": "garlic", "have": True})
        assert added.status_code == 200
        assert added.json()["have"] is True
        mine = client.get("/api/pantry").json()["items"]
        assert any(i["name"] == "garlic" and i["have"] for i in mine)
        off = client.post("/api/pantry/items", json={"name": "garlic", "have": False})
        assert off.json()["have"] is False
        singular = client.post("/api/pantry/items", json={"name": "sweet potato", "have": True})
        assert singular.json()["name"] == "sweet potatoes"
        catalog_names = [i["name"] for i in client.get("/api/pantry/catalog").json()["items"]]
        assert catalog_names.count("sweet potatoes") == 1
        assert "sweet potato" not in catalog_names


def test_overrides_roundtrip(tmp_path):
    with _client(tmp_path) as client:
        empty = client.get("/api/overrides")
        assert empty.status_code == 200
        assert empty.json()["items"] == []
        added = client.post(
            "/api/overrides",
            json={"from_name": "bone-in thighs", "to_name": "boneless thighs"},
        )
        assert added.status_code == 200
        items = added.json()["items"]
        assert len(items) == 1
        assert items[0]["from_name"] == "bone-in thighs"
        gone = client.delete(f"/api/overrides/{items[0]['id']}")
        assert gone.json()["items"] == []


def test_grocery_item_search_uses_catalog(tmp_path):
    with _client(tmp_path) as client:
        res = client.get("/api/grocery-items", params={"q": "cayen"})
        assert res.status_code == 200
        names = [i["name"] for i in res.json()["items"]]
        assert names
        assert names[0] == "cayenne pepper"


def test_grocery_item_search_bread_flour_and_one_ap_flour(tmp_path):
    with _client(tmp_path) as client:
        bread = client.get("/api/grocery-items", params={"q": "bread flour"}).json()
        names = [i["name"] for i in bread["items"]]
        assert names[0] == "bread flour"
        flour = client.get("/api/grocery-items", params={"q": "all purpose flour", "limit": 20}).json()
        ap = [n["name"] for n in flour["items"] if "purpose flour" in n["name"].replace("-", " ")]
        assert ap == ["all-purpose flour"]


def test_grocery_item_search_is_catalog_only(tmp_path):
    with _client(tmp_path) as client:
        db = connect()
        db.execute(
            "INSERT INTO ingredients (canonical_name, aliases_json, aisle) VALUES ('1 cup water', '[]', 'other')"
        )
        db.execute(
            "INSERT INTO ingredients (canonical_name, aliases_json, aisle) VALUES ('usb-c', '[]', 'other')"
        )
        db.commit()
        db.close()
        cup = client.get("/api/grocery-items", params={"q": "cup"}).json()
        names = [i["name"] for i in cup["items"]]
        assert all(not n[0].isdigit() for n in names if n)
        assert "1 cup water" not in names
        usb = client.get("/api/grocery-items", params={"q": "usb"}).json()
        assert "usb-c" not in [i["name"] for i in usb["items"]]
        jals = client.get("/api/grocery-items", params={"q": "jalap", "limit": 20}).json()
        peppers = [i["name"] for i in jals["items"] if "jalape" in i["name"]]
        assert len(peppers) == 1


def test_custom_grocery_line_stays_off_catalog(tmp_path):
    with _client(tmp_path) as client:
        plan_id = client.get("/api/plans/current").json()["id"]
        added = client.post(
            f"/api/plans/{plan_id}/grocery/lines",
            json={"name": "usb-c"},
        )
        assert added.status_code == 200
        assert added.json()["name"] == "usb-c"
        db = connect()
        row = db.execute(
            "SELECT id FROM ingredients WHERE canonical_name = ?", ("usb-c",)
        ).fetchone()
        db.close()
        assert row is None
        hits = client.get("/api/grocery-items", params={"q": "usb"}).json()
        assert "usb-c" not in [i["name"] for i in hits["items"]]
        client.post(f"/api/plans/{plan_id}/grocery")
        names = [x["name"] for x in client.get(f"/api/plans/{plan_id}/grocery").json()["lines"]]
        assert "usb-c" in names


def _second_onion_recipe(quantity: str) -> int:
    """A second catalog recipe that also uses onion, for plans built up over time."""
    db = connect()
    ts = now()
    db.execute(
        """INSERT INTO recipes (
            household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json,
            photo_path, created_at, updated_at
        ) VALUES (NULL, 'onion-tart', 'Onion tart', 4, 30, '[]', '[]', '',
            '{"instructions_copied_from_third_party": false}', '', ?, ?)""",
        (ts, ts),
    )
    rid = db.execute("SELECT id FROM recipes WHERE slug = 'onion-tart'").fetchone()["id"]
    db.execute(
        """INSERT INTO recipe_ingredients
           (recipe_id, ingredient_id, quantity, unit, note, sort)
           VALUES (?, 1, ?, '', '', 0)""",
        (rid, quantity),
    )
    db.commit()
    db.close()
    return int(rid)


def test_adding_a_recipe_to_an_existing_plan_updates_the_amount(tmp_path):
    """The reported glitch: a second recipe went on the plan, the amount didn't move (#90)."""
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        tart = _second_onion_recipe("2")
        pid = client.get("/api/plans/current").json()["id"]
        client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        first = next(x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"])
        assert first["quantity"] == "1"
        client.put(
            f"/api/plans/{pid}/slots",
            json={
                "slots": [
                    {"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4},
                    {"recipe_id": tart, "day_index": 2, "meal_type": "dinner", "servings": 4},
                ]
            },
        )
        after = next(x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"])
        assert after["quantity"] == "3"
        assert len(after["used_in"]) == 2


def test_a_hand_added_item_does_not_freeze_the_line(tmp_path):
    """Merging a hand-added item used to pin the amount, so later recipes never moved it."""
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        tart = _second_onion_recipe("3")
        pid = client.get("/api/plans/current").json()["id"]
        client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        client.post(f"/api/plans/{pid}/grocery/lines", json={"name": "onion", "quantity": "1"})
        merged = [x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"]]
        assert len(merged) == 1
        assert merged[0]["quantity"] == "2"
        client.put(
            f"/api/plans/{pid}/slots",
            json={
                "slots": [
                    {"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4},
                    {"recipe_id": tart, "day_index": 2, "meal_type": "dinner", "servings": 4},
                ]
            },
        )
        after = next(x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"])
        assert after["quantity"] == "4"


def test_an_edited_amount_still_survives_a_rebuild(tmp_path):
    """The household's own number is theirs to keep; only merging stopped minting one."""
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        pid = client.get("/api/plans/current").json()["id"]
        client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        onion = next(x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"])
        client.patch(f"/api/grocery/lines/{onion['id']}", json={"quantity": "9"})
        client.post(f"/api/plans/{pid}/grocery")
        kept = next(x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"])
        assert kept["quantity"] == "9"


def test_a_caught_crash_reaches_the_inbox_once_per_screen(tmp_path):
    """A crash reports itself so nobody has to, and a crash loop stays one Inbox item (#357)."""
    with _client(tmp_path) as client:
        crash = {"message": "setInlineSeen is not defined", "stack": "at Plan (Plan.jsx:108)",
                 "screen": "/", "pages": ["10:00:00 /recipes", "10:00:04 /"],
                 "errors": ["10:00:05 setInlineSeen is not defined"]}
        assert client.post("/api/client-errors", json=crash).json() == {"ok": True}
        assert client.post("/api/client-errors", json=crash).json() == {"ok": True}
        db = connect()
        rows = db.execute("SELECT message, screen, seen, snapshot_json FROM client_errors").fetchall()
        db.close()
        assert len(rows) == 1
        assert rows[0]["message"] == "setInlineSeen is not defined"
        assert rows[0]["seen"] == 2
        snapshot = json.loads(rows[0]["snapshot_json"])
        assert snapshot["stack"] == "at Plan (Plan.jsx:108)"
        assert snapshot["pages"] == crash["pages"]
        from app.admin_routes import _inbox, _inbox_new
        db = connect()
        item = next(i for i in _inbox(db)["items"] if i["kind"] == "crash")
        assert _inbox_new(db) >= 1
        db.close()
        assert item["status"] == "new"
        assert item["seen"] == 2
        assert item["note"] == "setInlineSeen is not defined"
        assert item["pages"] == crash["pages"]


def test_a_different_screen_is_its_own_crash(tmp_path):
    with _client(tmp_path) as client:
        for screen in ("/", "/grocery"):
            client.post("/api/client-errors", json={"message": "boom", "screen": screen})
        db = connect()
        assert len(db.execute("SELECT id FROM client_errors").fetchall()) == 2
        db.close()


def test_a_crash_emails_the_admin_at_most_once_an_hour(tmp_path, monkeypatch):
    """Crash emails (app/crash_alerts.py): the first one goes out, repeats within the hour wait,
    and the next email says how many happened meanwhile."""
    from app import crash_alerts
    sent = []
    monkeypatch.setattr(crash_alerts, "send", lambda message, screen, count, device: sent.append((screen, count)))
    with _client(tmp_path) as client:
        crash = {"message": "boom", "screen": "/grocery"}
        for _ in range(3):
            client.post("/api/client-errors", json=crash)
        assert sent == [("/grocery", 1)]
        client.post("/api/client-errors", json={"message": "boom", "screen": "/"})  # another kind
        assert sent == [("/grocery", 1), ("/", 1)]
        db = connect()
        db.execute("UPDATE crash_alerts SET last_sent_at = '2000-01-01T00:00:00+00:00'")
        db.commit()
        db.close()
        client.post("/api/client-errors", json=crash)
        assert sent[-1] == ("/grocery", 3)  # the two that waited, plus this one


def test_crash_email_goes_to_crash_email_to_or_the_admin(monkeypatch):
    from app import crash_alerts
    monkeypatch.delenv("CRASH_EMAIL_TO", raising=False)
    monkeypatch.setenv("ADMIN_EMAIL", "owner@example.com")
    assert crash_alerts.recipients() == ["owner@example.com"]
    monkeypatch.setenv("CRASH_EMAIL_TO", "a@example.com, b@example.com")
    assert crash_alerts.recipients() == ["a@example.com", "b@example.com"]


def test_crash_email_failure_never_raises(monkeypatch):
    from app import crash_alerts, mailer
    monkeypatch.setenv("ADMIN_EMAIL", "owner@example.com")
    monkeypatch.setattr(mailer, "mail_ready", lambda: True)
    monkeypatch.setattr(mailer, "public_url", lambda: "https://example.com")
    def broken(*args):
        raise RuntimeError("down")
    monkeypatch.setattr(mailer, "_send", broken)
    crash_alerts.send("boom", "/", 1, "Safari on Mac")  # logs, doesn't raise


def test_rebuild_keeps_checks_on_same_item(tmp_path):
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        pid = client.get("/api/plans/current").json()["id"]
        client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        groc = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        onion = next(x for x in groc if "onion" in x["name"])
        client.patch(f"/api/grocery/lines/{onion['id']}", json={"checked": True})
        rebuilt = client.post(f"/api/plans/{pid}/grocery").json()["lines"]
        still = next(x for x in rebuilt if "onion" in x["name"])
        assert still["checked"] is True
        assert still["quantity"] == onion["quantity"]


def test_dev_notes_do_not_copy_catalog(tmp_path):
    with _client(tmp_path) as client:
        saved = client.put("/api/recipes/1/dev-notes", json={"text": "same salad as 17661"})
        assert saved.status_code == 200
        assert saved.json()["id"] == 1
        assert saved.json()["catalog"] is True
        assert saved.json()["dev_notes"] == "same salad as 17661"
        assert client.get("/api/recipes/1").json()["dev_notes"] == "same salad as 17661"


def _link_soup_onion(tmp_path: Path) -> None:
    db = connect()
    db.execute(
        """INSERT INTO recipe_ingredients
           (recipe_id, ingredient_id, quantity, unit, note, sort)
           VALUES (1, 1, '1', '', '', 0)"""
    )
    db.commit()
    db.close()


def test_add_to_plan_keeps_catalog_recipe(tmp_path):
    with _client(tmp_path) as client:
        client.patch("/api/recipes/1", json={"in_place": True, "name": "Kitchen soup"})
        plan = client.get("/api/plans/current").json()
        saved = client.put(
            f"/api/plans/{plan['id']}/slots",
            json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]},
        )
        assert saved.status_code == 200
        slot = saved.json()["slots"][0]
        assert slot["recipe_id"] == 1
        assert slot["recipe_name"] == "Kitchen soup"
        rec = client.get("/api/recipes/1").json()
        assert rec["catalog"] is True
        assert rec["name"] == "Kitchen soup"
        assert rec["id"] == 1
        db = connect()
        copies = db.execute(
            "SELECT id FROM recipes WHERE household_id IS NOT NULL AND parent_recipe_id = 1"
        ).fetchall()
        catalog = db.execute(
            "SELECT name, household_id FROM recipes WHERE id = 1"
        ).fetchone()
        db.close()
        assert copies == []
        assert catalog["name"] == "Kitchen soup"
        assert catalog["household_id"] is None


def test_plan_slot_patch_and_grocery(tmp_path):
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        plan = client.get("/api/plans/current").json()
        pid = plan["id"]
        saved = client.put(
            f"/api/plans/{pid}/slots",
            json={
                "slots": [
                    {"recipe_id": 1, "day_index": None, "meal_type": "dinner", "servings": 4},
                    {"recipe_id": 1, "day_index": 3, "meal_type": "dinner", "servings": 4},
                ]
            },
        )
        a, b = saved.json()["slots"]
        groc = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        onion = next(x for x in groc if "onion" in x["name"])
        assert onion["quantity"] == "2"
        assert len([x for x in groc if "onion" in x["name"]]) == 1
        cooked = client.patch(f"/api/slots/{a['id']}", json={"cooked": True})
        assert cooked.json()["cooked"] is True
        after_cook = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        still = next(x for x in after_cook if "onion" in x["name"])
        assert still["id"] == onion["id"]
        assert still["quantity"] == "2"
        moved = client.patch(f"/api/slots/{a['id']}", json={"day_index": 2})
        assert moved.json()["cooked"] is True
        assert moved.json()["day_index"] == 2
        plan_now = client.get("/api/plans/current").json()
        thu = next(s for s in plan_now["slots"] if s["id"] == b["id"])
        assert thu["day_index"] == 3
        scaled = client.patch(f"/api/slots/{a['id']}", json={"servings": 8})
        assert scaled.json()["servings"] == 8
        after_scale = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        bigger = next(x for x in after_scale if "onion" in x["name"])
        assert bigger["quantity"] == "3"
        gone = client.delete(f"/api/slots/{a['id']}")
        assert gone.status_code == 200
        assert [s["id"] for s in gone.json()["slots"]] == [b["id"]]
        leftover = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        one = next(x for x in leftover if "onion" in x["name"])
        assert one["quantity"] == "1"
        parked = client.patch(f"/api/slots/{b['id']}", json={"unschedule": True})
        assert parked.json()["day_index"] is None
        still_shop = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        assert any("onion" in x["name"] for x in still_shop)
        client.delete(f"/api/slots/{b['id']}")
        empty = client.get(f"/api/plans/{pid}/grocery").json()["lines"]
        assert all("onion" not in x["name"] for x in empty)


def test_two_slots_keep_cooked_when_put_with_ids(tmp_path):
    with _client(tmp_path) as client:
        plan = client.get("/api/plans/current").json()
        saved = client.put(
            f"/api/plans/{plan['id']}/slots",
            json={
                "slots": [
                    {"recipe_id": 1, "day_index": 0, "meal_type": "dinner", "servings": 4},
                    {"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4},
                ]
            },
        )
        a, b = saved.json()["slots"]
        client.patch(f"/api/slots/{a['id']}", json={"cooked": True})
        moved = client.put(
            f"/api/plans/{plan['id']}/slots",
            json={
                "slots": [
                    {
                        "id": b["id"],
                        "recipe_id": 1,
                        "day_index": 4,
                        "meal_type": "dinner",
                        "servings": 4,
                    },
                    {
                        "id": a["id"],
                        "recipe_id": 1,
                        "day_index": 5,
                        "meal_type": "dinner",
                        "servings": 4,
                    },
                ]
            },
        )
        slots = moved.json()["slots"]
        assert slots[0]["cooked"] is False
        assert slots[0]["day_index"] == 4
        assert slots[1]["cooked"] is True
        assert slots[1]["day_index"] == 5


def test_explicit_food_dir_is_under_mount(monkeypatch, tmp_path):
    from app.main import _food_roots

    (tmp_path / "food").mkdir()
    monkeypatch.setenv("FOOD_DIR", str(tmp_path / "food"))
    roots = _food_roots()
    assert tmp_path / "food" in roots


def test_food_photo_is_not_spa_html(tmp_path, monkeypatch):
    from app.domain import recipe_photos

    import base64
    photo_dir = tmp_path / "photos"
    photo_dir.mkdir()
    (photo_dir / "sample.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aN1kAAAAASUVORK5CYII="
    ))
    monkeypatch.setenv("FOOD_DIR", str(photo_dir))
    monkeypatch.setattr(recipe_photos, "USE", {"sample.png"})
    with _client(tmp_path) as client:
        res = client.get("/food/sample.png")
        assert res.status_code == 200
        assert "image/png" in res.headers["content-type"]
        assert res.content.startswith(b"\x89PNG")


def _add_catalog(path: Path, slug: str, name: str, copied: bool, photo: str) -> None:
    db = connect()
    ts = now()
    db.execute(
        """INSERT INTO recipes (
            household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json,
            photo_path, created_at, updated_at
        ) VALUES (NULL, ?, ?, 4, 20, '[]', '[]', '', ?, ?, ?, ?)""",
        (
            slug,
            name,
            '{"instructions_copied_from_third_party": %s}' % ("true" if copied else "false"),
            photo,
            ts,
            ts,
        ),
    )
    db.commit()
    db.close()


def test_catalog_lists_only_rewritten_recipes_with_real_photos(tmp_path):
    _seed(tmp_path)
    _add_catalog(tmp_path, "copied", "Copied steps", True, "food/copied.jpg")
    _add_catalog(tmp_path, "stock", "Stock photo", False, "food/pasta-tomato.jpg")
    _add_catalog(tmp_path, "nophoto", "No photo", False, "")
    with TestClient(create_app(), cookies={"dd_guest": "feature-test-guest"}) as client:
        made = client.post(
            "/api/recipes",
            json={"name": "Our own stew", "ingredients": [], "instructions": []},
        )
        assert made.status_code == 200
        recipes = client.get("/api/recipes").json()["recipes"]
        names = [r["name"] for r in recipes]
        assert "Soup" in names
        assert "Our own stew" in names
        assert "Copied steps" not in names
        assert "No photo" not in names
        stock = next(r for r in recipes if r["name"] == "Stock photo")
        assert stock["photo_path"] == ""


def test_suggestions_require_approval_and_keep_feedback(tmp_path, monkeypatch):
    import app.routes as routes

    def suggestions(db, household_id, want, kept=None, plan_id=None):
        return ([{"id": 1, "reasons": []}], "Suggested dinners", {"1": []})

    monkeypatch.setattr(routes, "_suggest_meals", suggestions)
    with _client(tmp_path) as client:
        current = client.get("/api/plans/current").json()
        proposal = client.post("/api/plans", json={"meal_count": 1}).json()
        assert proposal["status"] == "suggested"
        assert client.get(f"/api/plans/{proposal['id']}/grocery").json()["lines"] == []
        assert client.get("/api/plans/current").json()["id"] == current["id"]
        assert client.get("/api/suggestions/current").json()["plan"]["id"] == proposal["id"]
        declined = client.post(f"/api/plans/{proposal['id']}/decision/decline").json()
        assert declined["status"] == "declined"
        assert declined["feedback"] == [{"recipe_id": "1", "liked": False}]
        assert client.get("/api/plans/current").json()["id"] == current["id"]
        assert client.post(f"/api/plans/{proposal['id']}/decision/approve").status_code == 409
        proposal = client.post("/api/plans", json={"meal_count": 1}).json()
        approved = client.post(f"/api/plans/{proposal['id']}/decision/approve").json()
        assert approved["status"] == "active"
        assert approved["decision"] == "approve"
        assert approved["original_recipe_ids"] == [1]
        assert client.get("/api/plans/current").json()["id"] == approved["id"]
        assert client.get("/api/suggestions/current").json()["plan"] is None


def test_suggestion_swaps_and_keeps_own_selections(tmp_path, monkeypatch):
    import app.routes as routes

    with _client(tmp_path) as client:
        db = connect()
        ts = now()
        db.execute("""INSERT INTO recipes (household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json, photo_path, created_at, updated_at)
            VALUES (NULL, 'pasta', 'Pasta', 2, 20, '[]', '[]', '', '{}', '', ?, ?)""", (ts, ts))
        rid = int(db.lastrowid)
        db.commit()
        db.close()
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: ([{"id": 1}, {"id": rid}], "Suggestions", {}))
        proposal = client.post("/api/plans", json={"meal_count": 1}).json()
        swapped = client.post(f"/api/plans/{proposal['id']}/swap/{proposal['slots'][0]['id']}").json()
        assert swapped["slots"][0]["recipe_id"] == rid
        assert swapped["changes"][0]["from"] == 1
        assert swapped["feedback"][0] == {"recipe_id": "1", "liked": False}
        assert client.post(f"/api/plans/{proposal['id']}/swap/{proposal['slots'][0]['id']}").status_code == 409
        active = client.get("/api/plans/current").json()
        client.put(f"/api/plans/{active['id']}/slots", json={"slots": [{"recipe_id": 1, "servings": 4}]})
        filled = client.post("/api/plans", json={"meal_count": 1, "keep_current": True}).json()
        assert [s["recipe_id"] for s in filled["slots"]] == [1, rid]
        assert filled["suggested_recipe_ids"] == [rid]
        assert client.post(f"/api/plans/{filled['id']}/swap/{filled['slots'][0]['id']}").status_code == 409


def test_resize_suggestion_preserves_plan_and_does_not_add_dislikes(tmp_path, monkeypatch):
    import app.routes as routes
    with _client(tmp_path) as client:
        db = connect()
        ids = [1]
        for index in range(5):
            ts = now()
            cur = db.execute("""INSERT INTO recipes (household_id, slug, name, servings, cooking_minutes,
                instructions_json, cookware_json, source_url, provenance_json, photo_path, created_at, updated_at)
                VALUES (NULL, ?, ?, 4, 20, '[]', '[]', '', '{}', '', ?, ?)""", (f"resize-{index}", f"Meal {index}", ts, ts))
            ids.append(int(cur.lastrowid))
        db.commit()
        db.close()
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: ([{"id": rid} for rid in ids], "Suggestions", {}))
        active = client.get("/api/plans/current").json()
        plan = client.post("/api/plans", json={"meal_count": 4}).json()
        assert len(plan["slots"]) == 4
        expanded = client.post(f"/api/plans/{plan['id']}/resize", json={"meal_count": 5}).json()
        assert [s["id"] for s in expanded["slots"][:4]] == [s["id"] for s in plan["slots"]]
        shrunk = client.post(f"/api/plans/{plan['id']}/resize", json={"meal_count": 2}).json()
        assert len(shrunk["slots"]) == 2
        assert shrunk["feedback"] == []
        assert len(shrunk["count_changes"]) == 2
        assert client.get("/api/plans/current").json()["id"] == active["id"]
        approved = client.post(f"/api/plans/{plan['id']}/decision/approve").json()
        assert len(approved["count_changes"]) == 2
        assert client.post(f"/api/plans/{plan['id']}/resize", json={"meal_count": 4}).status_code == 409


def test_real_suggestions_load_contextual_feedback(tmp_path, monkeypatch):
    import json
    import app.routes as routes
    monkeypatch.setattr(routes, "snapshots_for_accounts", lambda accounts: [])
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: [{"id": 1, "keys": ["1"], "name": "Chicken soup", "ingredients": ["chicken", "carrot"], "tags": [], "cooking_minutes": 20}])
    with _client(tmp_path) as client:
        current = client.get("/api/plans/current").json()
        db = connect()
        db.execute("UPDATE plans SET suggestion_json = ? WHERE id = ?", (json.dumps({"decision": "decline", "suggested_recipe_ids": [1], "changes": []}), current["id"]))
        db.commit()
        db.close()
        response = client.get("/api/suggestions/recipes")
        assert response.status_code == 200
        assert 1 in response.json()["recipe_ids"]


def test_suggestion_capabilities_and_fresh_meals(tmp_path, monkeypatch):
    import app.routes as routes
    with _client(tmp_path) as client:
        capabilities = client.get("/api/suggestions/capabilities").json()
        assert capabilities == {"version": 2, "review": True, "resize": True, "swap": True}
        db = connect()
        ts = now()
        cur = db.execute("""INSERT INTO recipes (household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json, photo_path, created_at, updated_at)
            VALUES (NULL, 'fresh', 'Fresh dinner', 4, 20, '[]', '[]', '', '{}', '', ?, ?)""", (ts, ts))
        fresh_id = int(cur.lastrowid)
        db.commit()
        db.close()
        active = client.get("/api/plans/current").json()
        client.put(f"/api/plans/{active['id']}/slots", json={"slots": [{"recipe_id": 1, "servings": 4}]})
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: ([{"id": 1}, {"id": fresh_id}], "Suggestions", {}))
        proposal = client.post("/api/plans", json={"meal_count": 1}).json()
        assert proposal["slots"][0]["recipe_id"] == fresh_id
        assert proposal["suggested_recipe_ids"] == [fresh_id]


def test_recipe_list_respects_diet_and_avoid_filters(tmp_path):
    _seed(tmp_path)
    _add_catalog(tmp_path, "turkey-chili", "Turkey Chili", False, "food/turkey-chili.jpg")
    _add_catalog(tmp_path, "garden-bowl", "Garden Bowl", False, "food/garden-bowl.jpg")
    _add_catalog(tmp_path, "peanut-noodles", "Peanut Noodles", False, "food/peanut-noodles.jpg")
    db = connect()
    db.execute("INSERT INTO ingredients (canonical_name, aliases_json, aisle) VALUES ('salmon fillet', '[]', 'meat')")
    db.execute("INSERT INTO ingredients (canonical_name, aliases_json, aisle) VALUES ('peanut butter', '[]', 'pantry')")
    garden = db.execute("SELECT id FROM recipes WHERE slug = 'garden-bowl'").fetchone()["id"]
    noodles = db.execute("SELECT id FROM recipes WHERE slug = 'peanut-noodles'").fetchone()["id"]
    salmon = db.execute("SELECT id FROM ingredients WHERE canonical_name = 'salmon fillet'").fetchone()["id"]
    pb = db.execute("SELECT id FROM ingredients WHERE canonical_name = 'peanut butter'").fetchone()["id"]
    db.execute("INSERT INTO recipe_ingredients (recipe_id, ingredient_id) VALUES (?, ?)", (garden, salmon))
    db.execute("INSERT INTO recipe_ingredients (recipe_id, ingredient_id) VALUES (?, ?)", (noodles, pb))
    db.commit()
    db.close()
    with TestClient(create_app(), cookies={"dd_guest": "feature-test-guest"}) as client:
        names = lambda: {r["name"] for r in client.get("/api/recipes").json()["recipes"]}
        assert {"Turkey Chili", "Garden Bowl", "Peanut Noodles", "Soup"} <= names()

        saved = client.put("/api/household", json={"prefs": {"filters": {
            "diets": ["omnivore", "vegan"], "avoids": ["none"]}}})
        assert saved.status_code == 200
        filters = client.get("/api/household").json()["prefs"]["filters"]
        assert filters["diets"] == ["vegan"]
        assert filters["avoids"] == []
        shown = names()
        assert "Turkey Chili" not in shown
        assert "Garden Bowl" not in shown  # salmon is in the ingredients, not the name
        assert {"Peanut Noodles", "Soup"} <= shown  # peanut butter is not dairy

        client.put("/api/household", json={"prefs": {"filters": {"diets": [], "avoids": ["fish"]}}})
        shown = names()
        assert "Turkey Chili" in shown
        assert "Garden Bowl" not in shown

        hidden_list = client.get("/api/recipes?hidden=true").json()["recipes"]
        assert hidden_list == []


def test_delete_saved_plans_protects_current_and_other_households(tmp_path):
    with _client(tmp_path) as client:
        current = client.get("/api/plans/current").json()
        assert client.delete(f"/api/plans/{current['id']}").status_code == 409
        draft = client.post("/api/plans", json={"draft": True, "source_plan_id": current["id"]}).json()
        assert client.delete(f"/api/plans/{draft['id']}").status_code == 200
        assert draft["id"] not in [p["id"] for p in client.get("/api/plans").json()["plans"]]
        assert client.get(f"/api/plans/{draft['id']}").status_code == 404
        assert client.delete("/api/plans/1").status_code == 404
        replacement = client.post("/api/plans", json={}).json()
        assert client.delete(f"/api/plans/{current['id']}").status_code == 200
        assert client.get("/api/plans/current").json()["id"] == replacement["id"]


def test_individual_prep_completion_and_whole_task_toggle(tmp_path):
    with _client(tmp_path) as client:
        recipe = client.post("/api/recipes", json={"name": "Prep test", "servings": 4, "instructions": [{"text": "Dice onions."}, {"text": "Mince onions."}]}).json()
        plan = client.get("/api/plans/current").json()
        client.put(f"/api/plans/{plan['id']}/slots", json={"slots": [{"recipe_id": recipe["id"], "servings": 4}]})
        task = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        # The Weekend prep sections need these from the server, not the "other" fallback.
        assert task["section"] == "herbs" and task["item"] == "Onions", (task["section"], task["item"])
        steps = task["meals"][0]["steps"]
        response = client.put(f"/api/prep/{task['id']}/steps", json={"recipe_id": recipe["id"], "key": steps[0]["key"], "done": True})
        assert response.status_code == 200
        partial_body = client.get(f"/api/plans/{plan['id']}/prep").json()
        partial = partial_body["tasks"][0]
        assert partial["id"] == task["id"] and partial["done"] is False
        assert [s["done"] for s in partial["meals"][0]["steps"]] == [True, False]
        # "By meal" view: the same steps under their meal, with the same keys and done state.
        [meal_group] = partial_body["meal_groups"]
        assert meal_group["id"] == recipe["id"] and meal_group["tasks"][0]["task_id"] == task["id"]
        assert [(s["key"], s["done"]) for s in meal_group["tasks"][0]["steps"]] == [(steps[0]["key"], True), (steps[1]["key"], False)]
        assert client.put(f"/api/prep/{task['id']}/steps", json={"recipe_id": recipe["id"], "key": "unknown", "done": True}).status_code == 404
        # The iPhone app decodes this body; an empty reply showed its full-screen error.
        assert client.patch(f"/api/prep/{task['id']}", json={"done": True}).json() == {"ok": True}
        complete = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        assert complete["done"] and all(s["done"] for s in complete["meals"][0]["steps"])
        client.put(f"/api/prep/{task['id']}/steps", json={"recipe_id": recipe["id"], "key": steps[0]["key"], "done": False})
        reopened = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        assert reopened["done"] is False
        assert [s["done"] for s in reopened["meals"][0]["steps"]] == [False, True]
        # #21: 👍/👎 with a reason on the whole item, shown back on the task.
        assert client.put(f"/api/prep/{task['id']}/feedback", json={"rating": -1, "reason": "kept_badly"}).status_code == 200
        voted = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        assert (voted["rating"], voted["reason"]) == (-1, "kept_badly")
        assert voted["section"] and voted["item"]
        assert client.put(f"/api/prep/{task['id']}/feedback", json={"rating": -1, "reason": "nope"}).status_code == 422
        # A 👎 can carry the user's own words, like a missing step's note. A 👍 drops them.
        noted = client.put(f"/api/prep/{task['id']}/feedback",
                           json={"rating": -1, "reason": "prep_differently", "note": "  Make the sauce the night before  "})
        assert noted.json()["note"] == "Make the sauce the night before"
        shown = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        assert (shown["reason"], shown["reason_note"]) == ("prep_differently", "Make the sauce the night before")
        inbox = json.loads(client.get("/admin/inbox").text.split("const DATA = ")[1].split(";\n")[0])
        feedback = [item for item in inbox["items"] if item["source"] == "prep" and item["recipe_id"] == recipe["id"]]
        assert feedback
        assert all((item["reason"], item["note"]) == ("Prep it differently", "Make the sauce the night before")
                   for item in feedback)
        assert client.put(f"/api/prep/{task['id']}/feedback", json={"rating": -1, "note": "x" * 501}).status_code == 422
        client.put(f"/api/prep/{task['id']}/feedback", json={"rating": 1, "note": "ignored"})
        assert client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]["reason_note"] == ""
        client.put(f"/api/prep/{task['id']}/feedback", json={"rating": 0})
        assert client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]["rating"] == 0


def test_searchable_swap_options_and_explicit_replacement(tmp_path, monkeypatch):
    import app.routes as routes
    with _client(tmp_path) as client:
        recipe = client.post("/api/recipes", json={"name": "Lemon chicken", "servings": 4,
                                                   "ingredients": [{"name": "lemon", "quantity": "1"}]}).json()
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: ([{"id": 1, "name": "Soup", "reasons": []}, {"id": recipe["id"], "name": "Lemon chicken", "ingredients": ["lemon"], "reasons": []}], "Suggestions", {}))
        proposal = client.post("/api/plans", json={"meal_count": 1}).json()
        slot = proposal["slots"][0]
        options = client.get(f"/api/plans/{proposal['id']}/swap-options/{slot['id']}?q=lemon").json()
        assert [r["id"] for r in options["recipes"]] == [recipe["id"]]
        assert client.post(f"/api/plans/{proposal['id']}/swap/{slot['id']}", json={"recipe_id": 2}).status_code == 409
        swapped = client.post(f"/api/plans/{proposal['id']}/swap/{slot['id']}", json={"recipe_id": recipe["id"]}).json()
        assert swapped["slots"][0]["recipe_id"] == recipe["id"]
        assert swapped["changes"][0]["to"] == recipe["id"]


def test_prep_progress_survives_regrouping_but_changed_steps_reset(tmp_path):
    with _client(tmp_path) as client:
        recipe = client.post("/api/recipes", json={"name": "Chicken dinner", "servings": 4, "instructions": [{"text": "Peel potatoes."}, {"text": "Dice onions."}]}).json()
        plan = client.get("/api/plans/current").json()
        client.put(f"/api/plans/{plan['id']}/slots", json={"slots": [{"recipe_id": recipe["id"], "servings": 4}]})
        task = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        first = task["meals"][0]["steps"][0]
        client.put(f"/api/prep/{task['id']}/steps", json={"recipe_id": recipe["id"], "key": first["key"], "done": True})
        client.patch(f"/api/recipes/{recipe['id']}", json={"name": "Chicken with mashed potatoes"})
        tasks = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"]
        potato = next(t for t in tasks if t["title"] == "Make mashed potatoes")
        assert potato["done"] and potato["meals"][0]["steps"][0]["done"]
        client.patch(f"/api/recipes/{recipe['id']}", json={"instructions": [{"text": "Peel and dice potatoes."}, {"text": "Dice onions."}]})
        tasks = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"]
        potato = next(t for t in tasks if t["title"] == "Make mashed potatoes")
        assert not potato["done"] and not potato["meals"][0]["steps"][0]["done"]


def test_prep_items_check_off_one_at_a_time(tmp_path):
    with _client(tmp_path) as client:
        client.patch("/api/recipes/1", json={"instructions": [
            {"text": "Dice the onion. Mince the garlic.", "prep": False},
            {"text": "Heat the oven.", "prep": False},
        ]})
        pid = client.get("/api/plans/current").json()["id"]
        client.put(f"/api/plans/{pid}/slots",
                   json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]})
        tasks = {t["title"]: t for t in client.get(f"/api/plans/{pid}/prep").json()["tasks"]}
        assert set(tasks) == {"Dice onion", "Mince garlic"}
        onion = tasks["Dice onion"]
        step = onion["meals"][0]["steps"][0]
        assert step["done"] is False and onion["done"] is False

        checked = client.put(f"/api/prep/{onion['id']}/steps",
                             json={"recipe_id": 1, "key": step["key"], "done": True})
        assert checked.status_code == 200 and checked.json()["done"] is True
        tasks = {t["title"]: t for t in client.get(f"/api/plans/{pid}/prep").json()["tasks"]}
        assert tasks["Dice onion"]["done"] is True
        assert tasks["Dice onion"]["meals"][0]["steps"][0]["done"] is True
        assert tasks["Mince garlic"]["done"] is False

        # Unchecking the whole task clears its items.
        client.patch(f"/api/prep/{onion['id']}", json={"done": False})
        tasks = {t["title"]: t for t in client.get(f"/api/plans/{pid}/prep").json()["tasks"]}
        assert tasks["Dice onion"]["meals"][0]["steps"][0]["done"] is False

        bad = client.put(f"/api/prep/{onion['id']}/steps", json={"recipe_id": 1, "key": "nope", "done": True})
        assert bad.status_code == 404


def test_prep_meals_carry_their_cook_day_and_missing_steps_can_be_added(tmp_path):
    from datetime import date, timedelta
    with _client(tmp_path) as client:
        client.patch("/api/recipes/1", json={"instructions": [
            {"text": "Dice the onion. Soak the beans overnight.", "prep": False},
            {"text": "Heat the oven.", "prep": False},
        ]})
        plan = client.get("/api/plans/current").json()
        pid = plan["id"]
        client.put(f"/api/plans/{pid}/slots",
                   json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]})
        day = (date.fromisoformat(plan["start_date"][:10]) + timedelta(days=1)).strftime("%a")
        tasks = {t["title"]: t for t in client.get(f"/api/plans/{pid}/prep").json()["tasks"]}
        assert tasks["Dice onion"]["meals"][0]["day"] == day  # #78: day label beside the step
        group = tasks["Dice onion"]["instruction_groups"][0]
        assert group["text"] == "Dice the onion."
        assert group["meals"][0]["day"] == day
        assert group["added"] is False
        assert "Refrigerate" in tasks["Dice onion"]["storage"]
        assert "Soak the beans overnight" not in tasks

        missing = client.get(f"/api/plans/{pid}/prep/missing").json()["meals"]
        assert missing[0]["day"] == day
        soak = next(s for s in missing[0]["steps"] if s["text"].startswith("Soak"))
        assert not any(s["text"] == "Dice the onion." for s in missing[0]["steps"])  # already in prep

        added = client.put(f"/api/plans/{pid}/prep/missing",
                           json={"recipe_id": 1, "key": soak["key"], "note": "takes all night"})
        assert added.status_code == 200
        tasks = {t["title"]: t for t in client.get(f"/api/plans/{pid}/prep").json()["tasks"]}
        assert tasks["Soak the beans overnight"]["meals"][0]["steps"][0]["added"] is True
        assert tasks["Soak the beans overnight"]["instruction_groups"][0]["added"] is True
        again = client.get(f"/api/plans/{pid}/prep/missing").json()["meals"][0]["steps"]
        assert next(s for s in again if s["key"] == soak["key"])["note"] == "takes all night"

        client.put(f"/api/plans/{pid}/prep/missing", json={"recipe_id": 1, "key": soak["key"], "added": False})
        tasks = {t["title"] for t in client.get(f"/api/plans/{pid}/prep").json()["tasks"]}
        assert "Soak the beans overnight" not in tasks
        bad = client.put(f"/api/plans/{pid}/prep/missing", json={"recipe_id": 1, "key": "nope"})
        assert bad.status_code == 404


def test_prep_json_progress_and_legacy_migration(tmp_path):
    import json
    with _client(tmp_path) as client:
        recipe = client.post("/api/recipes", json={"name": "Onion prep", "servings": 4, "instructions": [{"text": "Dice onions."}, {"text": "Mince onions."}]}).json()
        plan = client.get("/api/plans/current").json()
        client.put(f"/api/plans/{plan['id']}/slots", json={"slots": [{"recipe_id": recipe["id"], "servings": 4}]})
        task = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        first, second = task["meals"][0]["steps"]
        # Simulate completion already persisted by the JSON implementation.
        db = connect()
        db.execute("UPDATE prep_tasks SET completed_steps_json = ? WHERE id = ?", (json.dumps([f"{recipe['id']}:{first['key']}"]), task["id"]))
        db.commit()
        db.close()
        payload = {"recipe_id": recipe["id"], "key": second["key"], "done": True}
        assert client.put(f"/api/prep/{task['id']}/steps", json=payload).json()["done"] is True
        assert client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]["done"] is True
        payload["done"] = False
        assert client.put(f"/api/prep/{task['id']}/steps", json=payload).json()["done"] is False
        refreshed = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        assert [s["done"] for s in refreshed["meals"][0]["steps"]] == [True, False]
        # Simulate completion persisted by the other branch's per-step table.
        db = connect()
        db.execute("UPDATE prep_tasks SET done = 0, completed_steps_json = '[]' WHERE id = ?", (task["id"],))
        db.execute("CREATE TABLE prep_step_done (plan_id INTEGER, recipe_id INTEGER, step_key TEXT)")
        db.execute("INSERT INTO prep_step_done (plan_id, recipe_id, step_key) VALUES (?, ?, ?)", (plan["id"], recipe["id"], second["key"]))
        db.commit()
        db.close()
        from app.db.database import migrate_prep_completion
        with connect() as db:
            migrate_prep_completion(db)
            migrate_prep_completion(db)  # safe to run again
            assert db.execute("SELECT to_regclass('prep_step_done') AS name").fetchone()["name"] is None
            db.commit()
        refreshed = client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]
        assert [s["done"] for s in refreshed["meals"][0]["steps"]] == [False, True]
        payload["key"] = second["key"]
        client.put(f"/api/prep/{task['id']}/steps", json=payload)
        assert not any(s["done"] for s in client.get(f"/api/plans/{plan['id']}/prep").json()["tasks"][0]["meals"][0]["steps"])


def test_startup_does_not_import_catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("DINNERDESK_IMPORT_CATALOG", "1")
    with _client(tmp_path):
        with connect() as db:
            assert db.execute("SELECT COUNT(*) AS c FROM recipes").fetchone()["c"] == 2


def test_settings_and_taste_lab_share_one_filter_system(tmp_path, monkeypatch):
    """#1: Settings → Filters is the only filter system. Old Taste Lab filters are folded in
    once, then clearing Settings lets meals through even though the Lab snapshot still has them."""
    import app.routes as routes
    import app.taste_lab as taste_lab

    lab = [{
        "account_id": "1",
        "profile": {"diets": ["vegetarian"], "allergens": ["sesame"], "dislikes": ["olives"]},
        "swipes": [],
    }]
    monkeypatch.setattr(taste_lab, "snapshots_for_accounts", lambda accounts: [dict(s) for s in lab])
    monkeypatch.setattr(routes, "snapshots_for_accounts", lambda accounts: [dict(s) for s in lab])
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: [
        {"id": 1, "keys": ["1"], "name": "Olive tapenade pasta", "ingredients": ["olives", "pasta"], "tags": [], "cooking_minutes": 20},
        {"id": 2, "keys": ["2"], "name": "Sesame chicken", "ingredients": ["chicken", "sesame seeds"], "tags": [], "cooking_minutes": 20},
    ])
    with _client(tmp_path) as client:
        signup = client.post("/api/auth/signup", json={
            "email": "one@example.com", "password": "correct horse battery staple", "household_name": "One"})
        assert signup.status_code == 200

        # The Lab-only filters show up in Settings, so nothing silently stops applying.
        filters = client.get("/api/household").json()["prefs"]["filters"]
        assert filters["diets"] == ["vegetarian"]
        assert filters["allergens"] == ["sesame"]
        assert filters["avoids"] == ["olives"]
        assert client.get("/api/taste").json()["profile"] == {
            "diets": ["vegetarian"], "allergens": ["sesame"], "dislikes": ["olives"]}

        # Taste Lab saves only its keys; cook time from Settings survives.
        client.put("/api/household", json={"prefs": {"filters": {"time": "30"}}})
        client.put("/api/household", json={"prefs": {"filters": {"diets": ["omnivore"], "allergens": [], "avoids": []}}})
        filters = client.get("/api/household").json()["prefs"]["filters"]
        assert filters["time"] == "30"
        assert filters["allergens"] == [] and filters["avoids"] == []
        # Cleared in one place means cleared everywhere: the old Lab profile isn't folded back.
        assert client.get("/api/taste").json()["profile"]["allergens"] == []

        response = client.get("/api/suggestions/recipes")
        assert response.status_code == 200
        assert {1, 2} <= set(response.json()["recipe_ids"])

        # The tour sends diets, avoids and time; an allergy set elsewhere stays.
        client.put("/api/household", json={"prefs": {"filters": {"allergens": ["sesame"]}}})
        client.put("/api/household", json={"prefs": {"filters": {"diets": ["omnivore"], "avoids": [], "time": "any"}}})
        assert client.get("/api/household").json()["prefs"]["filters"]["allergens"] == ["sesame"]
        response = client.get("/api/suggestions/recipes")
        assert 2 not in response.json()["recipe_ids"]


def test_filter_food_search_selects_specific_ingredients(tmp_path):
    with _client(tmp_path) as client:
        created = client.post("/api/recipes", json={
            "name": "Pepper skillet", "servings": 4,
            "ingredients": [{"name": name, "quantity": "1"} for name in
                            ["red bell pepper", "red bell peppers", "green bell pepper", "yellow bell pepper", "ground turkey", "ground beef"]],
            "instructions": [{"text": "Cook the skillet."}],
        })
        assert created.status_code == 200
        peppers = client.get("/api/filter-items", params={"q": "bell peppers"}).json()["items"]
        assert any("red" in item["name"] for item in peppers)
        assert any("green" in item["name"] for item in peppers)
        assert any("yellow" in item["name"] for item in peppers)
        # Catalog and recipe ingredients share one choice for singular/plural names.
        from app.domain.pantry_catalog import item_key
        keys = [item_key(item["name"]) for item in peppers]
        assert len(keys) == len(set(keys))
        assert keys.count("red bell pepper") == 1
        ground = client.get("/api/filter-items", params={"q": "ground"}).json()["items"]
        assert any("turkey" in item["name"] for item in ground)
        assert any("beef" in item["name"] for item in ground)
        assert client.get("/api/filter-items", params={"q": "not-a-real-food-xyz"}).json()["items"] == []
        assert client.get("/api/filter-items").json()["items"] == []
        selected = peppers[0]["name"]
        saved = client.put("/api/household", json={"prefs": {"filters": {"allergens": [selected]}}}).json()
        assert selected in saved["prefs"]["filters"]["allergens"]
        assert selected in client.get("/api/household").json()["prefs"]["filters"]["allergens"]


def test_unknown_api_requests_say_what_happened(tmp_path, caplog):
    """#2: a request no route takes gets a clear JSON answer and a log line with the app build,
    instead of the website catch-all turning it into a bare 405."""
    import logging
    client = _client(tmp_path)
    with caplog.at_level(logging.WARNING, logger="dinnerdesk.api"):
        missing = client.post("/api/no-such-route", headers={"X-Dinnerdesk-App": "ios 1.0 (7)"})
        wrong = client.delete("/api/health")
        included = client.post("/api/recipes/1")
        auth = client.patch("/api/auth/status")
    assert missing.status_code == 404
    assert missing.json() == {"error": "not_found", "detail": "route", "method": "POST", "path": "/api/no-such-route"}
    assert wrong.status_code == 405
    assert wrong.json()["allowed"] == ["GET"]
    assert wrong.headers["allow"] == "GET"
    assert included.status_code == 405
    assert "GET" in included.json()["allowed"] and "POST" not in included.json()["allowed"]
    assert auth.status_code == 405 and auth.json()["allowed"] == ["GET"]
    assert "POST /api/no-such-route -> 404" in caplog.text and "ios 1.0 (7)" in caplog.text
    assert client.get("/api/health").json() == {"ok": True}  # real routes still win


def test_download_my_data_has_the_kitchen_and_no_secrets(tmp_path):
    """#64: one JSON file with this household's data; never passwords or tokens."""
    with _client(tmp_path) as client:
        pid = client.get("/api/plans/current").json()["id"]
        client.put(f"/api/plans/{pid}/slots",
                   json={"slots": [{"recipe_id": 1, "day_index": 0, "meal_type": "dinner", "servings": 4}]})
        client.put("/api/household", json={"prefs": {"filters": {"avoids": ["olives"]}}})
        res = client.get("/api/household/export")
        assert res.status_code == 200
        assert "attachment" in res.headers["content-disposition"]
        data = res.json()
        assert data["household"]["prefs"]["filters"]["avoids"] == ["olives"]
        assert any(p["meals"] for p in data["plans"])
        for key in ("favorites", "pantry", "meal_ratings", "prep_feedback", "taste_lab"):
            assert key in data
        text = res.text
        assert "password_hash" not in text and "token_hash" not in text


def test_download_my_data_has_your_sign_in_details_only(tmp_path):
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "you@example.com", "password": "correct horse battery staple",
                                              "household_name": "Ours"})
        data = client.get("/api/household/export").json()
        assert data["your_account"]["email"] == "you@example.com"
        assert set(data["your_account"]) == {"email", "recovery_email", "email_verified_at", "created_at"}
        assert all(set(m) == {"email", "created_at"} for m in data["members"])


def test_download_recipes_include_ingredients_and_tags_only_for_this_household(tmp_path):
    with _client(tmp_path) as client:
        created = client.post('/api/recipes', json={
            'name': 'Our soup', 'ingredients': [
                {'name': 'carrot', 'quantity': '2'},
                {'name': 'onion', 'quantity': '1/2'},
            ], 'tags': ['soup', 'tested'],
        })
        assert created.status_code in (200, 201)
        recipe_id = created.json()['id']
        empty = client.post('/api/recipes', json={'name': 'Empty recipe'}).json()
        db = connect()
        db.execute("UPDATE recipe_ingredients SET unit = 'cups', note = 'finely chopped' WHERE recipe_id = ? AND sort = 1", (recipe_id,))
        db.execute("INSERT INTO recipe_tags (recipe_id, tag) VALUES (2, 'private-tag')")
        db.execute("INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity) VALUES (2, 1, 'secret-quantity')")
        db.commit()
        db.close()
        exported = client.get('/api/household/export')
        assert exported.status_code == 200
        recipes = {r['id']: r for r in exported.json()['recipes_you_added']}
        assert set(recipes) == {recipe_id, empty['id']}
        assert recipes[recipe_id]['tags'] == ['soup', 'tested']
        ingredients = recipes[recipe_id]['ingredients']
        assert [i['quantity'] for i in ingredients] == ['2', '1/2']
        assert [i['sort'] for i in ingredients] == [0, 1]
        assert all(i['name'] and i['ingredient_id'] for i in ingredients)
        assert ingredients[1]['unit'] == 'cups'
        assert ingredients[1]['note'] == 'finely chopped'
        assert recipes[empty['id']]['ingredients'] == []
        assert recipes[empty['id']]['tags'] == []
        assert 'private-tag' not in exported.text
        assert 'secret-quantity' not in exported.text
def _upload_photo_data(color="green"):
    import base64
    from io import BytesIO
    from PIL import Image
    image = BytesIO()
    Image.new('RGB', (24, 24), color).save(image, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(image.getvalue()).decode()


def test_admin_photo_update_persists_and_copy_is_independent(tmp_path, monkeypatch):
    monkeypatch.setenv('FOOD_DIR', str(tmp_path))
    with _client(tmp_path) as client:
        updated = client.patch('/api/recipes/1', json={'photo_data': _upload_photo_data()})
        assert updated.status_code == 200
        photo = updated.json()['photo_path']
        assert photo.startswith('food/admin-upload-')
        assert client.get('/api/recipes/1').json()['photo_path'] == photo
        assert client.get('/' + photo).status_code == 200
        copied = client.patch('/api/recipes/1', json={'as_copy': True, 'photo_data': _upload_photo_data()})
        assert copied.status_code == 200
        assert copied.json()['photo_path'] != photo
        assert client.get('/api/recipes/1').json()['photo_path'] == photo
        invalid = client.patch('/api/recipes/1', json={'photo_data': 'invalid', 'name': 'Bad edit'})
        assert invalid.status_code == 400
        assert client.get('/api/recipes/1').json()['photo_path'] == photo
        assert client.get('/api/recipes/1').json()['name'] == 'Soup'
        from app.db.catalog import upsert_catalog_recipe
        db = connect()
        upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'photo_path': 'food/soup.jpg'}, {})
        db.commit()
        db.close()
        assert client.get('/api/recipes/1').json()['photo_path'] == photo
        assert client.patch('/api/recipes/2', json={'photo_data': _upload_photo_data()}).status_code == 404



def test_photo_updates_require_admin(tmp_path, monkeypatch):
    monkeypatch.setenv('FOOD_DIR', str(tmp_path))
    with _client(tmp_path, admin=False) as client:
        assert client.patch('/api/recipes/1', json={'photo_data': _upload_photo_data()}).status_code == 403
        assert client.put('/api/recipes/1/photos/credit', json={'path': 'food/soup.jpg', 'credit': 'Other'}).status_code == 403
    assert not list(tmp_path.iterdir())


def test_admin_photo_credits_are_per_upload_and_survive_catalog_import(tmp_path, monkeypatch):
    from app.db.catalog import upsert_catalog_recipe
    from app.deps import optional_admin

    monkeypatch.setenv('FOOD_DIR', str(tmp_path))
    with _client(tmp_path) as client:
        photos_url = '/api/recipes/1/photos'
        first = client.post(photos_url, json={'photo_data': _upload_photo_data("red")}).json()['photos'][-1]
        gallery = client.post(photos_url, json={'photo_data': _upload_photo_data("blue")}).json()['photos']
        second = next(photo for photo in gallery if photo.get('uploaded') and photo['path'] != first['path'])
        assert first['uploaded'] and second['uploaded']
        credit_url = f'{photos_url}/credit'
        assert client.put(credit_url, json={'path': 'food/soup.jpg', 'credit': 'Other'}).status_code == 400
        assert client.put(credit_url, json={'path': first['path'], 'credit': 'Deanna, Dinnerdesk developer (AI-enhanced)'}).status_code == 200
        assert client.put(credit_url, json={'path': second['path'], 'credit': '  Guest photographer  '}).status_code == 200
        assert client.put(f'{photos_url}/primary', json={'path': second['path']}).status_code == 200

        with connect() as db:
            upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'photo_path': 'food/soup.jpg',
                                       'instructions_copied_from_third_party': False}, {})
            db.commit()
        admin = client.app.dependency_overrides.pop(optional_admin)
        try:
            photos = {p['path']: p for p in client.get('/api/recipes/1').json()['photos']}
        finally:
            client.app.dependency_overrides[optional_admin] = admin
        assert photos[first['path']]['credit'] == 'Photo: Deanna, Dinnerdesk developer (AI-enhanced)'
        assert photos[second['path']]['credit'] == 'Photo: Guest photographer'
        assert photos[second['path']]['primary']
        assert not photos[first['path']]['ai']

        cleared = client.put(credit_url, json={'path': second['path'], 'credit': ''}).json()
        assert cleared['photos'][0]['credit'] == 'Photo uploaded to Dinnerdesk'
        assert client.request('DELETE', photos_url, json={'path': first['path']}).status_code == 200
        with connect() as db:
            flags = json.loads(db.execute("SELECT provenance_json FROM recipes WHERE id = 1").fetchone()["provenance_json"])
        assert not flags.get('uploaded_photo_credits')


def test_admin_can_change_and_restore_existing_catalog_photo_credit(tmp_path, monkeypatch):
    from app.deps import optional_admin
    from app.domain import recipe_photos

    original_source = "https://example.com/photo"
    with _client(tmp_path) as client:
        monkeypatch.setattr(recipe_photos, "USE", {"soup.jpg": None})
        monkeypatch.setattr(recipe_photos, "CREDITS", {
            "soup.jpg": {"credit": "Original photographer", "source_url": original_source},
        })
        recipe = "/api/recipes/1"
        endpoint = f"{recipe}/photos/credit"
        original = client.get(recipe).json()["photos"][0]
        assert original["credit"] == "Photo: Original photographer"
        edited = client.put(endpoint, json={"path": original["path"], "credit": "Deanna, Dinnerdesk developer"})
        assert edited.status_code == 200
        assert edited.json()["photos"][0]["credit_override"] == "Deanna, Dinnerdesk developer"
        admin = client.app.dependency_overrides.pop(optional_admin)
        try:
            public_photo = client.get(recipe).json()["photos"][0]
            assert public_photo["credit"] == "Photo: Deanna, Dinnerdesk developer"
            assert public_photo["source_url"] == original_source
            assert "credit_override" not in public_photo
        finally:
            client.app.dependency_overrides[optional_admin] = admin
        reset = client.put(endpoint, json={"path": original["path"], "credit": ""})
        assert reset.status_code == 200 and reset.json()["photos"][0] == original


def test_fill_plan_uses_edited_ingredients_and_excludes_kept_recipes(tmp_path, monkeypatch):
    import app.routes as routes
    with _client(tmp_path) as client:
        active = client.get('/api/plans/current').json()
        client.put(f"/api/plans/{active['id']}/slots", json={'slots': [{'recipe_id': 1, 'servings': 6}]})
        client.patch('/api/recipes/1', json={'ingredients': [{'name': 'bell pepper', 'quantity': '2'}]})
        monkeypatch.setattr(routes, '_load_household_recipes', lambda *args: [
            {'id': 1, 'name': 'Soup', 'ingredients': ['onion'], 'tags': []},
            {'id': 2, 'name': 'Pepper bowl', 'ingredients': ['bell pepper'], 'tags': []},
        ])
        routes._invalidate_all_pools()
        captured = {}
        def pick(recipes, *args, **kwargs):
            captured['recipes'] = recipes
            captured['plan_ings'] = kwargs['plan_ings']
            return [{**recipes[0], 'reasons': ['shares 1 with this plan']}]
        monkeypatch.setattr(routes, 'pick_meals', pick)
        monkeypatch.setattr(routes, 'snapshots_for_accounts', lambda *args: [])
        # Test ranking context directly; recipe 2 belongs to another kitchen in the seed.
        db = connect()
        try:
            picked, _, _ = routes._suggest_meals(db, 1, 1, {1})
        finally:
            db.close()
        assert [r['id'] for r in captured['recipes']] == [2]
        assert captured['plan_ings'] == {'bell pepper'}
        assert picked[0]['reasons'] == ['shares 1 with this plan']
        assert client.get('/api/plans/current').json()['id'] == active['id']
def test_admin_catalog_tags_are_global_and_survive_import(tmp_path):
    from app.db.catalog import upsert_catalog_recipe
    with _client(tmp_path) as client:
        saved = client.patch('/api/recipes/1', json={'tags': ['low_carb_pasta', 'tested']})
        assert saved.status_code == 200
        assert saved.json()['tags'] == ['low_carb_pasta', 'tested']
        db = connect()
        from app.routes import _recipe_out
        row = db.execute('SELECT * FROM recipes WHERE id = 1').fetchone()
        assert _recipe_out(db, row, 2)['tags'] == ['low_carb_pasta', 'tested']
        upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'tags': ['old']}, {})
        db.commit()
        assert client.get('/api/recipes/1').json()['tags'] == ['low_carb_pasta', 'tested']
        copied = client.patch('/api/recipes/1', json={'as_copy': True, 'tags': ['copy']})
        assert copied.status_code == 200
        assert copied.json()['tags'] == ['copy']
        assert client.get('/api/recipes/1').json()['tags'] == ['low_carb_pasta', 'tested']
        assert client.patch('/api/recipes/1', json={'tags': []}).json()['tags'] == []
        upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'tags': ['old']}, {})
        db.commit()
        db.close()
        assert client.get('/api/recipes/1').json()['tags'] == []


def test_catalog_tags_require_admin(tmp_path):
    with _client(tmp_path, admin=False) as client:
        assert client.patch('/api/recipes/1', json={'tags': ['changed']}).status_code == 403


def test_pool_drops_builds_that_race_an_invalidation():
    import app.routes as routes
    from app.domain.pool import build_pool
    pool = build_pool([], [], [], set())
    routes._invalidate_all_pools()
    gen = routes._pool_generation(7)
    routes._invalidate_pool(7)  # a write commits while the build is in flight
    routes._store_pool(7, gen, (), pool)
    assert 7 not in routes._POOLS

    gen = routes._pool_generation(8)
    routes._invalidate_all_pools()  # a catalog-wide change also outdates it
    routes._store_pool(8, gen, (), pool)
    assert 8 not in routes._POOLS

    gen = routes._pool_generation(9)
    routes._store_pool(9, gen, (), pool)
    assert routes._POOLS[9] == ((), pool)
    routes._invalidate_all_pools()


def test_api_responses_report_server_timing(tmp_path):
    with _client(tmp_path) as client:
        response = client.get("/api/suggestions/recipes")
        assert response.status_code == 200
        timing = response.headers["Server-Timing"]
        assert timing.startswith("app;dur=")
        assert "queries" in timing.split("db;dur=", 1)[1].split(",", 1)[0]
        for phase in ("pool", "learn", "fit", "filter", "greedy", "notes"):
            assert f"suggest.{phase};dur=" in timing


def test_pool_is_built_once_and_rebuilt_only_when_filters_change(tmp_path, monkeypatch):
    import app.routes as routes
    builds = []
    load = routes._load_household_recipes
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: builds.append(1) or load(*args))
    with _client(tmp_path) as client:
        for _ in range(3):
            assert client.get("/api/suggestions/recipes").status_code == 200
            assert client.get("/api/recipes").status_code == 200
        assert len(builds) == 1
        client.put("/api/household", json={"prefs": {"name_only": True}})
        client.get("/api/suggestions/recipes")
        assert len(builds) == 1  # saving other settings doesn't touch the hard filters
        client.put("/api/household", json={"prefs": {"filters": {"allergens": ["sesame"]}}})
        client.get("/api/suggestions/recipes")
        assert len(builds) == 2


def test_avoided_meals_fill_in_only_when_too_few_fit(tmp_path, monkeypatch):
    import app.routes as routes
    monkeypatch.setattr(routes, "snapshots_for_accounts", lambda accounts: [])
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: [
        {"id": 1, "keys": ["1"], "name": "Olive pasta", "ingredients": ["olives", "pasta"], "tags": [], "cooking_minutes": 20},
        {"id": 2, "keys": ["2"], "name": "Bean chili", "ingredients": ["beans", "tomato"], "tags": [], "cooking_minutes": 20},
    ])
    with _client(tmp_path) as client:
        client.put("/api/household", json={"prefs": {"filters": {"avoids": ["olives"]}}})
        db = connect()
        try:
            one, _, _ = routes._suggest_meals(db, 1, 1)
            two, _, reasons = routes._suggest_meals(db, 1, 2)
        finally:
            db.close()
        assert [m["id"] for m in one] == [2]
        assert [m["id"] for m in two] == [2, 1]
        assert reasons["1"][0] == routes.BACKUP_REASON


def _fresh_suggestion_kitchen(monkeypatch):
    """Twenty dinners with real rows, ranked from a fixed list. Dinners 3, 13 have chicken."""
    import app.routes as routes
    monkeypatch.setattr(routes, "snapshots_for_accounts", lambda accounts: [])
    foods = ["mushroom", "tomato", "rice", "chicken", "lemon", "pasta", "olives", "spinach", "tofu", "corn"]
    db = connect()
    ids = {}
    for i in range(1, 21):
        ts = now()
        cur = db.execute("""INSERT INTO recipes (household_id, slug, name, servings, cooking_minutes,
            instructions_json, cookware_json, source_url, provenance_json, photo_path, created_at, updated_at)
            VALUES (NULL, ?, ?, 4, 20, '[]', '[]', '', '{}', '', ?, ?)""", (f"fresh-{i}", f"Dinner {i}", ts, ts))
        ids[i] = int(cur.lastrowid)
    db.commit()
    db.close()
    recipes = [{"id": ids[i], "keys": [str(ids[i])], "name": f"Dinner {i}", "ingredients": [foods[i % 10], foods[(i * 3) % 10]],
                "tags": [], "cooking_minutes": 20} for i in range(1, 21)]
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: [dict(r) for r in recipes])
    return routes, ids


def _ingredients(routes, ids):
    recipes = {r["id"]: r for r in routes._load_household_recipes()}
    return {food for rid in ids for food in recipes[rid]["ingredients"]}


def test_saved_suggestion_is_shown_until_something_it_was_ranked_from_changes(tmp_path, monkeypatch):
    with _client(tmp_path) as client:
        routes, ids = _fresh_suggestion_kitchen(monkeypatch)
        proposal = client.post("/api/plans", json={"meal_count": 4}).json()
        ranked = routes._suggest_meals
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: pytest.fail("a matching stamp must not re-rank"))
        assert client.get("/api/suggestions/current").json()["plan"]["suggested_recipe_ids"] == proposal["suggested_recipe_ids"]
        monkeypatch.setattr(routes, "_suggest_meals", ranked)
        avoid = sorted(_ingredients(routes, proposal["suggested_recipe_ids"]))[0]
        client.put("/api/household", json={"prefs": {"filters": {"avoids": [avoid]}}})
        fresh = client.get("/api/suggestions/current").json()["plan"]
        assert fresh["id"] == proposal["id"]
        assert len(fresh["suggested_recipe_ids"]) == 4
        assert avoid not in _ingredients(routes, fresh["suggested_recipe_ids"])
        assert [s["recipe_id"] for s in fresh["slots"]] == fresh["suggested_recipe_ids"]


def test_swaps_keep_a_suggestion_and_survive_a_re_rank(tmp_path, monkeypatch):
    with _client(tmp_path) as client:
        routes, ids = _fresh_suggestion_kitchen(monkeypatch)
        proposal = client.post("/api/plans", json={"meal_count": 3}).json()
        swapped = client.post(f"/api/plans/{proposal['id']}/swap/{proposal['slots'][0]['id']}").json()
        chosen = swapped["slots"][0]["recipe_id"]
        assert client.get("/api/suggestions/current").json()["plan"]["suggested_recipe_ids"] == swapped["suggested_recipe_ids"]
        monkeypatch.setattr(routes, "_ranking_code", lambda: "a new ranker")
        fresh = client.get("/api/suggestions/current").json()["plan"]
        assert chosen in fresh["suggested_recipe_ids"]
        assert len(fresh["slots"]) == 3
        assert fresh["changes"] == swapped["changes"]
        assert client.get("/api/suggestions/current").json()["plan"] == fresh


def test_swaps_use_the_saved_next_ranked_meals(tmp_path, monkeypatch):
    with _client(tmp_path) as client:
        routes, ids = _fresh_suggestion_kitchen(monkeypatch)
        proposal = client.post("/api/plans", json={"meal_count": 3}).json()
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: pytest.fail("swaps must not rank again"))
        slot = proposal["slots"][0]
        options = client.get(f"/api/plans/{proposal['id']}/swap-options/{slot['id']}").json()["recipes"]
        assert len(options) == routes.SWAP_SPARES
        assert not {o["id"] for o in options} & set(proposal["suggested_recipe_ids"])
        swapped = client.post(f"/api/plans/{proposal['id']}/swap/{slot['id']}").json()
        assert swapped["slots"][0]["recipe_id"] == options[0]["id"]
        bigger = client.post(f"/api/plans/{proposal['id']}/resize", json={"meal_count": 4}).json()
        assert bigger["slots"][3]["recipe_id"] == options[1]["id"]


def test_suggestion_saved_before_stamps_is_re_ranked(tmp_path, monkeypatch):
    import json
    with _client(tmp_path) as client:
        routes, ids = _fresh_suggestion_kitchen(monkeypatch)
        proposal = client.post("/api/plans", json={"meal_count": 2}).json()
        db = connect()
        meta = json.loads(db.execute("SELECT suggestion_json FROM plans WHERE id = ?", (proposal["id"],)).fetchone()["suggestion_json"])
        del meta["stamp"], meta["ranked_with"]
        db.execute("UPDATE plans SET suggestion_json = ? WHERE id = ?", (json.dumps(meta), proposal["id"]))
        db.commit()
        db.close()
        fresh = client.get("/api/suggestions/current").json()["plan"]
        assert fresh["suggested_recipe_ids"] == proposal["suggested_recipe_ids"]
        db = connect()
        assert "stamp" in json.loads(db.execute("SELECT suggestion_json FROM plans WHERE id = ?", (proposal["id"],)).fetchone()["suggestion_json"])
        db.close()


def test_new_diet_drops_a_swapped_in_meal_that_breaks_it(tmp_path, monkeypatch):
    with _client(tmp_path) as client:
        routes, ids = _fresh_suggestion_kitchen(monkeypatch)
        proposal = client.post("/api/plans", json={"meal_count": 2}).json()
        chicken = next(ids[i] for i in (3, 13) if ids[i] not in proposal["suggested_recipe_ids"])
        swapped = client.post(f"/api/plans/{proposal['id']}/swap/{proposal['slots'][0]['id']}", json={"recipe_id": chicken}).json()
        assert swapped["slots"][0]["recipe_id"] == chicken
        client.put("/api/household", json={"prefs": {"filters": {"diets": ["vegetarian"]}}})
        fresh = client.get("/api/suggestions/current").json()["plan"]
        assert chicken not in fresh["suggested_recipe_ids"]
        assert len(fresh["suggested_recipe_ids"]) == 2
        assert "chicken" not in _ingredients(routes, fresh["suggested_recipe_ids"])


def test_a_write_re_ranks_the_suggestion_before_it_is_opened(tmp_path, monkeypatch):
    with _client(tmp_path) as client:
        routes, _ = _fresh_suggestion_kitchen(monkeypatch)
        proposal = client.post("/api/plans", json={"meal_count": 4}).json()
        routes._drain_refreshes()
        avoid = sorted(_ingredients(routes, proposal["suggested_recipe_ids"]))[0]
        client.put("/api/household", json={"prefs": {"filters": {"avoids": [avoid]}}})
        assert list(routes._REFRESH_DUE) == [1]
        routes._drain_refreshes()
        monkeypatch.setattr(routes, "_suggest_meals", lambda *args: pytest.fail("the background rank already ran"))
        fresh = client.get("/api/suggestions/current").json()["plan"]
        assert avoid not in _ingredients(routes, fresh["suggested_recipe_ids"])
        client.get("/api/plans/current")
        assert not routes._REFRESH_DUE  # reads schedule nothing


def test_server_start_queues_every_pending_suggestion(tmp_path, monkeypatch):
    with _client(tmp_path) as client:
        routes, _ = _fresh_suggestion_kitchen(monkeypatch)
        client.post("/api/plans", json={"meal_count": 2})
        routes._REFRESH_DUE.clear()
        started = []
        monkeypatch.setattr(routes.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: started.append(kw["name"])})())
        monkeypatch.setattr(routes, "_REFRESH_WORKER", None)
        db = connect()
        routes.start_suggestion_refresher(db)
        db.close()
        assert started == ["suggestion-refresh"]
        assert list(routes._REFRESH_DUE) == [1]


def test_short_rank_matches_the_front_of_a_long_one(tmp_path, monkeypatch):
    # Plans rank only the meals they need, which is safe only while this holds.
    import app.routes as routes
    monkeypatch.setattr(routes, "snapshots_for_accounts", lambda accounts: [])
    foods = ["beans", "tomato", "rice", "chicken", "lemon", "pasta", "olives", "spinach", "tofu", "corn"]
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: [
        {"id": i, "keys": [str(i)], "name": f"Dinner {i}", "ingredients": [foods[i % 10], foods[(i * 3) % 10], foods[(i + 4) % 10]],
         "tags": [], "cooking_minutes": 20}
        for i in range(1, 25)
    ])
    with _client(tmp_path) as client:
        client.put("/api/household", json={"prefs": {"filters": {"avoids": ["olives"]}}})
        db = connect()
        try:
            long, _, _ = routes._suggest_meals(db, 1, 400)
            for want in (1, 4, 10, 22):
                short, _, _ = routes._suggest_meals(db, 1, want)
                assert [m["id"] for m in short] == [m["id"] for m in long[:want]]
        finally:
            db.close()


def test_pizza_breakfast_and_snacks_do_not_load(tmp_path):
    from app.db.catalog import upsert_catalog_recipe
    with _client(tmp_path) as client:
        db = connect()
        upsert_catalog_recipe(db, {
            "slug": "frittata", "name": "Spinach frittata", "servings": 2,
            "photo_path": "food/f.jpg", "instructions_copied_from_third_party": False,
        }, {})
        db.commit()
        frittata = db.execute("SELECT id FROM recipes WHERE slug = 'frittata'").fetchone()["id"]
        db.close()
        names = {r["name"] for r in client.get("/api/recipes?limit=500").json()["recipes"]}
        assert "Spinach frittata" not in names and "Soup" in names
        assert client.get(f"/api/recipes/{frittata}").status_code == 404
        db = connect()
        db.execute(
            "INSERT INTO plans (household_id, start_date, days, title, created_at) VALUES (1, date('now'), 7, 'Week', ?)",
            (now(),),
        )
        pid = db.execute("SELECT id FROM plans WHERE household_id = 1").fetchone()["id"]
        db.commit()
        db.close()
        added = client.put(
            f"/api/plans/{pid}/slots",
            json={"slots": [{"recipe_id": frittata, "day_index": 0, "meal_type": "dinner", "servings": 2}]},
        )
        assert added.status_code == 400


def test_retired_catalog_recipe_is_offered_nowhere_but_still_opens(tmp_path):
    import app.routes as routes
    from app.db.catalog import upsert_catalog_recipe
    with _client(tmp_path) as client:
        recipe = {"slug": "old-salad", "name": "Old Salad", "servings": 4, "photo_path": "food/old.jpg",
                  "instructions_copied_from_third_party": False, "ingredients": [{"name": "lettuce"}]}
        db = connect()
        upsert_catalog_recipe(db, recipe, {})
        db.commit()
        rid = db.execute("SELECT id FROM recipes WHERE slug = 'old-salad'").fetchone()["id"]
        routes._invalidate_all_pools()
        assert "Old Salad" in {r["name"] for r in client.get("/api/recipes").json()["recipes"]}

        upsert_catalog_recipe(db, {**recipe, "retired": True}, {})
        db.commit()
        db.close()
        routes._invalidate_all_pools()
        assert "Old Salad" not in {r["name"] for r in client.get("/api/recipes?q=old").json()["recipes"]}
        assert client.get(f"/api/recipes/{rid}").status_code == 200


def test_test_households_are_left_out_of_cross_household_learning(tmp_path, monkeypatch, capsys):
    import sys
    from app.insights import is_test_household, real_households_sql
    with _client(tmp_path) as client:
        signup = client.post("/api/auth/signup", json={
            "email": "Tester@Example.com", "password": "correct horse battery staple", "household_name": "Tester"})
        assert signup.status_code == 200
        db = connect()
        hid = db.execute("SELECT household_id FROM users WHERE email = 'tester@example.com'").fetchone()["household_id"]
        assert not is_test_household(db, hid)

        import scripts.set_test_household as script
        monkeypatch.setattr(sys, "argv", ["set_test_household.py", "TESTER@example.com"])
        script.main()
        assert f"Household {hid} (Tester, 1 member(s)) is now a test household." in capsys.readouterr().out
        assert is_test_household(db, hid)
        real = {r["id"] for r in db.execute(f"SELECT id FROM households WHERE {real_households_sql('id')}")}
        assert hid not in real and real  # other households still count

        # The household still works normally, and the flag can't be set from the app.
        assert client.get("/api/suggestions/recipes").status_code == 200
        client.put("/api/household", json={"prefs": {"is_test": 0}, "name": "Tester"})
        assert is_test_household(db, hid)

        monkeypatch.setattr(sys, "argv", ["set_test_household.py", "tester@example.com", "--real"])
        script.main()
        assert not is_test_household(db, hid)
        db.close()


def test_report_a_suggestion_keeps_why_it_was_suggested(tmp_path, monkeypatch):
    import app.routes as routes
    monkeypatch.setattr(routes, "snapshots_for_accounts", lambda accounts: [])
    monkeypatch.setattr(routes, "_load_household_recipes", lambda *args: [
        {"id": 1, "keys": ["1"], "name": "Soup", "ingredients": ["onion", "carrot"], "tags": [], "cooking_minutes": 20},
    ])
    with _client(tmp_path) as client:
        client.put("/api/household", json={"prefs": {"filters": {"allergens": ["sesame"], "avoids": ["olives"]}}})
        made = client.post("/api/plans", json={"meal_count": 1})
        assert made.status_code == 200, made.text
        proposal = made.json()
        context = proposal["context"]
        assert context["filters"]["allergens"] == ["sesame"] and context["filters"]["avoids"] == ["olives"]
        assert context["meals"] and context["meals"][0]["id"] == proposal["suggested_recipe_ids"][0]
        assert context["meals"][0]["rank"] >= 1 and context["ranked_out_of"] >= 1
        assert {"priority", "backup"} <= set(context["pool"]) and "liked" in context["taste"]

        sent = client.post(f"/api/plans/{proposal['id']}/report", json={"note": "  Too much chicken  "})
        assert sent.status_code == 200
        assert client.post(f"/api/plans/{proposal['id']}/report", json={"note": "x" * 1001}).status_code == 422
        assert client.post("/api/plans/999999/report", json={"note": "not mine"}).status_code == 404

        reports = client.get("/api/dev/plan-reports").json()["reports"]
        assert len(reports) == 1 and reports[0]["note"] == "Too much chicken"
        snap = reports[0]["snapshot"]
        assert snap["plan"]["id"] == proposal["id"] and snap["plan"]["context"]["filters"]["avoids"] == ["olives"]
        assert snap["filters_when_reported"]["allergens"] == ["sesame"]
        assert client.get("/api/household/export").json()["plan_reports"][0]["note"] == "Too much chicken"


def test_report_a_recipe_keeps_how_it_stood_against_the_filters(tmp_path):
    with _client(tmp_path) as client:
        # A household edit adds the avoided ingredient; the report sees the recipe as edited.
        client.patch("/api/recipes/1", json={"ingredients": [{"name": "kalamata olives", "quantity": "1 cup"}]})
        recipe = client.get("/api/recipes/1").json()
        word = "olives"
        client.put("/api/household", json={"prefs": {"filters": {"avoids": [word]}}})
        sent = client.post("/api/recipes/1/report", json={"reason": "diet", "note": "  Has something we avoid  "})
        assert sent.status_code == 200
        assert client.post("/api/recipes/1/report", json={"reason": "nope"}).status_code == 422
        assert client.post("/api/recipes/1/report", json={"reason": "other", "note": "x" * 1001}).status_code == 422
        assert client.post("/api/recipes/999999/report", json={"reason": "other"}).status_code == 404

        reports = client.get("/api/dev/recipe-reports").json()["reports"]
        assert len(reports) == 1
        r = reports[0]
        assert (r["recipe_id"], r["reason"], r["note"]) == (1, "diet", "Has something we avoid")
        snap = r["snapshot"]
        assert snap["recipe"]["name"] == recipe["name"] and snap["filters"]["avoids"] == [word]
        assert snap["passes_diets_and_allergies"] is True
        assert snap["recipe"]["ingredients"][0]["name"] == "kalamata olives"
        assert "olive" in snap["matched_avoid_words"]
        assert client.get("/api/household/export").json()["recipe_reports"][0]["reason"] == "diet"


def test_report_a_grocery_item_keeps_the_line_as_they_saw_it(tmp_path):
    with _client(tmp_path) as client:
        _link_soup_onion(tmp_path)
        pid = client.get("/api/plans/current").json()["id"]
        client.put(f"/api/plans/{pid}/slots",
                   json={"slots": [{"recipe_id": 1, "day_index": 1, "meal_type": "dinner", "servings": 4}]})
        onion = next(x for x in client.get(f"/api/plans/{pid}/grocery").json()["lines"] if "onion" in x["name"])
        sent = client.post(f"/api/grocery/lines/{onion['id']}/report", json={"reason": "aisle", "note": "  It's produce  "})
        assert sent.status_code == 200
        assert client.post(f"/api/grocery/lines/{onion['id']}/report", json={"reason": "nope"}).status_code == 422
        assert client.post("/api/grocery/lines/999999/report", json={"reason": "other"}).status_code == 404

        data = json.loads(client.get("/admin/inbox").text.split("const DATA = ")[1].split(";\n")[0])
        item = next(i for i in data["items"] if i["source"] == "ingredient")
        from app.domain.report_options import ReportCatalog
        assert data["report_reasons"] == {kind: ReportCatalog.labels(kind) for kind in ("recipe", "ingredient")}
        assert data["report_reasons"]["ingredient"][item["reason"]] == "In the wrong aisle"
        assert (item["kind"], item["reason"], item["note"]) == ("ingredient", "aisle", "It's produce")
        assert "onion" in item["item_name"] and item["snapshot"]["line"]["id"] == onion["id"]
        assert client.get("/admin/inbox/count").json() == {"new": 1}
        assert client.post(f"/admin/inbox/ingredient/{item['id']}", json={"status": "done"}).status_code == 200
        assert client.get("/admin/inbox/count").json() == {"new": 0}
        assert client.get("/api/household/export").json()["ingredient_reports"][0]["reason"] == "aisle"


def test_admin_review_pages(tmp_path):
    with _client(tmp_path) as client:
        client.post("/api/recipes/1/report", json={"reason": "steps", "note": "Step 3 is missing"})
        page = client.get("/admin/inbox")
        assert page.status_code == 200 and "text/html" in page.headers["content-type"]
        assert "Step 3 is missing" in page.text and "/*DATA*/null" not in page.text
        # The old report pages became the Inbox.
        for name in ("recipe-reports", "plan-reports", "prep-feedback"):
            assert client.get(f"/admin/{name}").status_code == 404
        for name in ("variant-review", "recipe-tags", "users"):
            page = client.get(f"/admin/{name}")
            assert page.status_code == 200 and "/*DATA*/null" not in page.text, name
        assert client.get("/admin/nope").status_code == 404


def test_recipe_tags_page_shows_swept_suggestions(tmp_path, monkeypatch):
    from app import admin_routes

    with _client(tmp_path) as client:
        recipe = client.get("/api/recipes").json()["recipes"][0]
        slug = client.get(f"/api/recipes/{recipe['id']}").json()["slug"]
        (tmp_path / "recipe_tag_suggestions.json").write_text(json.dumps({"suggestions": [
            {"slug": slug, "dimension": "Cuisine", "tag": "Sweep-test cuisine", "source": "ai", "by": "", "note": ""},
            {"slug": "not-in-this-catalog", "dimension": "Cuisine", "tag": "Orphan tag", "source": "ai", "by": "", "note": ""},
        ]}))
        monkeypatch.setattr(admin_routes, "catalog_dir", lambda: tmp_path)
        page = client.get("/admin/recipe-tags").text
        assert f'"tag": "Sweep-test cuisine", "source": "ai", "by": "", "note": "", "recipe_id": {recipe["id"]}' in page
        assert "Orphan tag" not in page and "Good for kids / picky eaters" in page


def test_recipe_tags_page_saves_tags_to_the_database(tmp_path):
    with _client(tmp_path) as client:
        recipe = client.get("/api/recipes").json()["recipes"][0]
        rid = recipe["id"]
        saved = client.post("/admin/recipe-tags", json={"recipes": [
            {"id": rid, "tags": ["California American", " Spicy ", "spicy", ""]}]})
        assert saved.status_code == 200
        assert saved.json()["recipes"][str(rid)] == ["California American", "Spicy"]
        assert sorted(client.get(f"/api/recipes/{rid}").json()["tags"]) == ["California American", "Spicy"]
        # The page shows what's saved, and a later catalog sync keeps it over the recipe file.
        assert '"tags": ["California American", "Spicy"]' in client.get("/admin/recipe-tags").text
        from app.db.database import connect
        conn = connect()
        try:
            flags = json.loads(conn.execute("SELECT provenance_json FROM recipes WHERE id = ?", (rid,)).fetchone()["provenance_json"])
        finally:
            conn.close()
        assert flags["admin_tags_edited"] is True


def test_recipe_tags_save_is_all_or_nothing(tmp_path):
    with _client(tmp_path) as client:
        rid = client.get("/api/recipes").json()["recipes"][0]["id"]
        before = client.get(f"/api/recipes/{rid}").json()["tags"]
        bad = client.post("/admin/recipe-tags", json={"recipes": [
            {"id": rid, "tags": ["Thai"]}, {"id": 999999, "tags": ["Thai"]}]})
        assert bad.status_code == 404
        assert client.get(f"/api/recipes/{rid}").json()["tags"] == before
        assert client.post("/admin/recipe-tags", json={"recipes": [{"id": rid}]}).status_code == 400


def test_recipe_tags_save_is_admin_only(tmp_path):
    with _client(tmp_path, admin=False) as client:
        assert client.post("/admin/recipe-tags", json={"recipes": [{"id": 1, "tags": ["Thai"]}]}).status_code == 403


def test_admin_review_pages_are_admin_only(tmp_path):
    with _client(tmp_path, admin=False) as client:
        for name in ("variant-review", "recipe-tags", "users", "inbox"):
            assert client.get(f"/admin/{name}").status_code == 403

def test_import_recipe_returns_a_draft_and_saves_nothing(tmp_path, monkeypatch):
    from app.domain import recipe_import

    page = """<script type="application/ld+json">{"@type": "Recipe", "name": "Weeknight dal",
      "recipeYield": "6", "totalTime": "PT40M", "recipeIngredient": ["1 cup red lentils", "2 tsp cumin"],
      "recipeInstructions": [{"@type": "HowToStep", "text": "Simmer the lentils."}]}</script>"""
    monkeypatch.setattr(recipe_import, "fetch_page", lambda url: (page, url))
    with _client(tmp_path, admin=False) as client:
        before = len(client.get("/api/recipes", params={"mine": "true"}).json()["recipes"])
        draft = client.post("/api/recipes/import", json={"url": "https://example.com/dal"})
        assert draft.status_code == 200
        body = draft.json()
        assert body["name"] == "Weeknight dal"
        assert body["servings"] == 6
        assert body["cooking_minutes"] == 40
        assert body["ingredient_lines"] == ["1 cup red lentils", "2 tsp cumin"]
        assert len(client.get("/api/recipes", params={"mine": "true"}).json()["recipes"]) == before

        saved = client.post("/api/recipes", json={**body, "imported": True, "tags": ["imported"]})
        assert saved.status_code == 200
        assert saved.json()["instructions_source"] == "import"
        assert saved.json()["source_url"] == "https://example.com/dal"
        mine = client.get("/api/recipes", params={"mine": "true"}).json()["recipes"]
        assert [r["name"] for r in mine if r["name"] == "Weeknight dal"] == ["Weeknight dal"]
        assert all(not r["catalog"] for r in mine)


def test_import_recipe_reports_a_page_without_one(tmp_path, monkeypatch):
    from app.domain import recipe_import

    real_fetch = recipe_import.fetch_page
    monkeypatch.setattr(recipe_import, "fetch_page", lambda url: ("<html>no recipe</html>", url))
    with _client(tmp_path, admin=False) as client:
        res = client.post("/api/recipes/import", json={"url": "https://example.com/blog"})
        assert res.status_code == 422
        assert res.json()["error"] == "no_recipe"
        monkeypatch.setattr(recipe_import, "fetch_page", real_fetch)
        assert client.post("/api/recipes/import", json={"url": "http://127.0.0.1/"}).json()["error"] == "bad_url"


def test_cooks_edit_their_own_recipes_but_not_the_catalog(tmp_path):
    with _client(tmp_path, admin=False) as client:
        made = client.post(
            "/api/recipes",
            json={"name": "Our tacos", "ingredients": [{"quantity": "", "name": "1 lb ground beef"}],
                  "instructions": [{"text": "Brown the beef", "prep": False, "ings": ""}]},
        ).json()
        assert made["instructions_source"] == "household"
        assert made["ingredients"][0]["quantity"] == "1 lb"
        patched = client.patch(f"/api/recipes/{made['id']}", json={"name": "Our fish tacos"})
        assert patched.status_code == 200
        assert patched.json()["name"] == "Our fish tacos"
        assert client.patch(f"/api/recipes/{made['id']}", json={"as_copy": True}).status_code == 403
        assert client.patch("/api/recipes/1", json={"name": "Not ours"}).status_code == 403
        assert client.patch("/api/recipes/2", json={"name": "Not ours"}).status_code == 404
        assert client.delete(f"/api/recipes/{made['id']}").status_code == 200


def _png() -> bytes:
    from io import BytesIO
    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (8, 8), (200, 80, 40)).save(out, "PNG")
    return out.getvalue()


def test_imported_recipe_keeps_a_copy_of_its_photo_and_the_link(tmp_path, monkeypatch):
    from app.domain import recipe_import

    monkeypatch.setattr(recipe_import, "fetch_image", lambda url: _png())
    import app.routes
    monkeypatch.setattr(app.routes, "fetch_image", lambda url: _png())
    with _client(tmp_path, admin=False) as client:
        made = client.post("/api/recipes", json={
            "name": "Marry me chicken", "imported": True, "source_url": "https://example.com/r",
            "photo_url": "https://example.com/r.jpg",
        }).json()
        assert made["photo_path"].startswith("food/admin-upload-")
        assert made["photo_source_url"] == "https://example.com/r.jpg"
        assert made["photos"][0]["credit"] == "Imported recipe photo"
        assert made["photos"][0]["source_url"] == "https://example.com/r"
        assert client.get(f"/{made['photo_path']}").status_code == 200


def test_imported_recipe_falls_back_to_the_photo_link(tmp_path, monkeypatch):
    import app.routes
    from app.domain.recipe_import import RecipeImportError

    def blocked(url):
        raise RecipeImportError("blocked", "no")

    monkeypatch.setattr(app.routes, "fetch_image", blocked)
    with _client(tmp_path, admin=False) as client:
        made = client.post("/api/recipes", json={
            "name": "Linked photo", "imported": True, "photo_url": "https://example.com/r.jpg",
        }).json()
        assert made["photo_path"] == "https://example.com/r.jpg"
        card = next(r for r in client.get("/api/recipes", params={"mine": "true"}).json()["recipes"] if r["id"] == made["id"])
        assert card["photo_path"] == "https://example.com/r.jpg"


def test_cooks_own_photo_wins_over_the_sites(tmp_path, monkeypatch):
    import base64
    import app.routes

    monkeypatch.setattr(app.routes, "fetch_image", lambda url: (_ for _ in ()).throw(AssertionError("not fetched")))
    own = "data:image/png;base64," + base64.b64encode(_png()).decode()
    with _client(tmp_path, admin=False) as client:
        made = client.post("/api/recipes", json={
            "name": "My photo", "imported": True, "photo_url": "https://example.com/r.jpg", "photo_data": own,
        }).json()
        assert made["photo_path"].startswith("food/admin-upload-")
        assert made["photo_source_url"] == "https://example.com/r.jpg"
        assert made["photos"][0]["credit"] == "Photo uploaded to Dinnerdesk"
        assert made["photos"][0]["source_url"] == ""
        assert client.post("/api/recipes", json={"name": "Bad", "photo_data": "data:text/plain;base64,aGk="}).status_code == 400


def test_bug_reports_show_the_version_and_whether_it_was_behind(tmp_path, monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "abc1234def")
    with _client(tmp_path) as client:
        for app, note in [("web abc1234", "current tab"), ("web 0000000", "old tab"), ("ios 1.2 (34)", "old phone"),
                          ("ios 1.3 (40)", "new phone"), ("web", "no build")]:
            client.post("/api/feedback", json={"kind": "bug", "note": note}, headers={"X-Dinnerdesk-App": app})
        got = {i["note"]: (i["version"], i["behind"]) for i in client.get("/api/dev/feedback").json()["feedback"]}
        assert got == {"current tab": ("web abc1234", ""), "old tab": ("web 0000000", "server was on abc1234"),
                       "old phone": ("ios 1.2 (34)", "newest is ios 1.3 (40)"), "new phone": ("ios 1.3 (40)", ""),
                       "no build": ("web", "")}


def test_bug_reports_and_feature_requests(tmp_path):
    with _client(tmp_path) as client:
        sent = client.post("/api/feedback", json={"kind": "bug", "note": "  Grocery list froze  ", "screen": "grocery"},
                           headers={"X-Dinnerdesk-App": "ios 1.2 (34)"})
        assert sent.status_code == 200
        assert client.post("/api/feedback", json={"kind": "feature", "note": "Dark mode please"}).status_code == 200
        assert client.post("/api/feedback", json={"kind": "praise", "note": "hi"}).status_code == 422
        assert client.post("/api/feedback", json={"kind": "bug", "note": ""}).status_code == 422
        assert client.post("/api/feedback", json={"kind": "bug", "note": "   "}).status_code == 422
        assert client.post("/api/feedback", json={"kind": "bug", "note": "x" * 2001}).status_code == 422

        items = client.get("/api/dev/feedback").json()["feedback"]
        assert [i["kind"] for i in items] == ["feature", "bug"]
        bug = items[1]
        assert (bug["note"], bug["status"]) == ("Grocery list froze", "new")
        assert bug["snapshot"]["app"] == "ios 1.2 (34)" and bug["snapshot"]["screen"] == "grocery"

        assert client.put(f"/api/dev/feedback/{bug['id']}/status", json={"status": "planned"}).status_code == 200
        assert client.put(f"/api/dev/feedback/{bug['id']}/status", json={"status": "maybe"}).status_code == 422
        assert client.put("/api/dev/feedback/999999/status", json={"status": "done"}).status_code == 404
        assert client.get("/api/dev/feedback").json()["feedback"][1]["status"] == "planned"
        assert {f["kind"] for f in client.get("/api/household/export").json()["feedback"]} == {"bug", "feature"}

        client.app.dependency_overrides.clear()
        assert client.get("/api/dev/feedback").status_code == 403
        assert client.put("/api/dev/feedback/1/status", json={"status": "done"}).status_code == 403




def test_recipe_list_reports_how_many_recipes_search_covers(tmp_path):
    with _client(tmp_path) as client:
        body = client.get("/api/recipes", params={"limit": 1}).json()
        assert len(body["recipes"]) == 1
        assert body["total"] >= 1
        assert client.get("/api/recipes", params={"q": "zzzz-no-such-recipe"}).json()["total"] == body["total"]




def test_bug_reports_can_carry_private_screenshots(tmp_path, monkeypatch):
    import os
    shots_dir = tmp_path / "shots"
    monkeypatch.setenv("FEEDBACK_DIR", str(shots_dir))
    with _client(tmp_path) as client:
        shot = _upload_photo_data()
        sent = client.post("/api/feedback", json={"kind": "bug", "note": "Button overlaps", "screenshots": [shot, shot]})
        assert sent.status_code == 200
        assert client.post("/api/feedback", json={"kind": "bug", "note": "x", "screenshots": [shot] * 4}).status_code == 422
        bad = client.post("/api/feedback", json={"kind": "bug", "note": "x", "screenshots": ["data:image/png;base64,bm90IGFuIGltYWdl"]})
        assert bad.status_code == 400

        item = client.get("/api/dev/feedback").json()["feedback"][0]
        assert len(item["screenshots"]) == 2
        image = client.get(item["screenshots"][0])
        assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
        assert client.get(f"/api/dev/feedback/{item['id']}/screenshots/2").status_code == 404

        # Stored privately: not in the public photo folder, and not reachable as a food photo.
        names = item["snapshot"]["screenshots"]
        assert sorted(os.listdir(shots_dir)) == sorted(names)
        assert not any(n in os.listdir(os.environ["FOOD_DIR"]) for n in names)
        assert client.get(f"/food/{names[0]}").status_code == 404

        # Only admins can see them.
        client.app.dependency_overrides.clear()
        assert client.get(f"/api/dev/feedback/{item['id']}/screenshots/0").status_code in (401, 403)




def test_catalog_keeps_only_ready_recipes(tmp_path):
    from app.db.catalog import ready, remove_unready, upsert_catalog_recipe

    assert ready({"instructions_copied_from_third_party": False, "photo_path": "food/a.jpg"})
    assert not ready({"instructions_copied_from_third_party": True, "photo_path": "food/a.jpg"})
    assert not ready({"instructions_copied_from_third_party": False, "photo_path": ""})
    with _client(tmp_path) as client:
        db = connect()
        for slug in ("copied", "planned"):
            upsert_catalog_recipe(db, {"slug": slug, "servings": 2, "photo_path": "food/a.jpg",
                                       "instructions_copied_from_third_party": True}, {})
        planned = db.execute("SELECT id FROM recipes WHERE slug = 'planned'").fetchone()["id"]
        db.execute("INSERT INTO plan_slots (plan_id, recipe_id) VALUES (1, ?)", (planned,))
        kept = [row["slug"] for row in remove_unready(db)]
        db.commit()
        slugs = {row["slug"] for row in db.execute("SELECT slug FROM recipes")}
        db.close()
        assert kept == ["planned"]
        assert "copied" not in slugs and "soup" in slugs and "secret" in slugs


def test_dev_notes_are_admin_only(tmp_path):
    with _client(tmp_path, admin=False) as client:
        assert "dev_notes" not in client.get("/api/recipes/1").json()
        assert client.put("/api/recipes/1/workflow", json={"to_edit": True, "dev_notes": "Private"}).status_code == 403


def test_catalog_import_removes_recipe_marked_unready(tmp_path, monkeypatch):
    from app.db.catalog import import_recipes, remove_unready

    recipes = tmp_path / "catalog" / "recipes"
    recipes.mkdir(parents=True)
    copied = {"servings": 4, "photo_path": "food/soup.jpg", "instructions_copied_from_third_party": True}
    (recipes / "soup.json").write_text(json.dumps({"slug": "soup", **copied}))
    (recipes / "fresh.json").write_text(json.dumps({"slug": "fresh", **copied}))
    with _client(tmp_path):
        monkeypatch.setenv("DINNERDESK_CATALOG_DIR", str(tmp_path / "catalog"))
        db = connect()
        import_recipes(db, {})
        remove_unready(db)
        db.commit()
        slugs = {row["slug"] for row in db.execute("SELECT slug FROM recipes")}
        db.close()
        assert "soup" not in slugs and "fresh" not in slugs


def test_admin_keeps_dev_notes_after_toggles(tmp_path):
    with _client(tmp_path) as client:
        client.put("/api/recipes/1/dev-notes", json={"text": "note"})
        for toggle in ("favorite", "hidden", "try"):
            assert client.put(f"/api/recipes/1/{toggle}", json={"on": True}).json()["dev_notes"] == "note"


def test_admin_recipe_actions_save_optional_notes_and_show_them_in_queues(tmp_path, monkeypatch):
    import app.routes as routes

    monkeypatch.setattr(routes, "collect_flagged_recipes", lambda root: [])
    monkeypatch.setattr(routes, "save_flagged_recipes", lambda *args: None)
    with _client(tmp_path) as client:
        workflow = "/api/recipes/1/workflow"
        updated = client.put(workflow, json={"to_edit": True, "dev_notes": "Rewrite the final step"})
        assert updated.status_code == 200 and updated.json()["to_edit"]
        assert updated.json()["dev_notes"] == "Rewrite the final step"
        assert client.put(workflow, json={"delete_requested": True}).json()["dev_notes"] == "Rewrite the final step"
        visibility = "/api/recipes/1/retired"
        soon = client.put(visibility, json={"on": False, "coming_soon": True, "dev_notes": "Needs a photo"})
        assert soon.json()["manual_coming_soon"] and soon.json()["dev_notes"] == "Needs a photo"
        checked = client.put("/api/recipes/1/reviewed", json={"on": True, "dev_notes": "Cooked, photo pending"})
        assert checked.json()["reviewed"] and checked.json()["dev_notes"] == "Cooked, photo pending"
        queues = client.get("/api/dev/ingredient-review/flagged").json()["queues"]
        for key in ("to_edit", "coming_soon", "delete_requested"):
            assert queues[key][0]["dev_notes"] == "Cooked, photo pending"
        hidden = client.put(visibility, json={"on": True, "dev_notes": ""})
        assert hidden.json()["retired"] and hidden.json()["dev_notes"] == ""



def _guest_home(client) -> int:
    client.get("/api/household")
    with connect() as db:
        return db.execute("SELECT household_id FROM guest_sessions").fetchone()["household_id"]


def test_download_my_data_folds_old_taste_lab_filters_in(tmp_path, monkeypatch):
    """#101: an allergy set only in old Taste Lab is in the file, even before Settings is opened."""
    import app.taste_lab as taste_lab
    lab = [{"account_id": "x", "profile": {"allergens": ["sesame"]}, "swipes": []}]
    monkeypatch.setattr(taste_lab, "snapshots_for_accounts", lambda accounts: [dict(s) for s in lab])
    with _client(tmp_path) as client:
        data = client.get("/api/household/export").json()
        assert data["household"]["prefs"]["filters"]["allergens"] == ["sesame"]
        assert data["complete"] is True and data["missing"] == []


def test_download_my_data_says_when_taste_lab_is_missing(tmp_path, monkeypatch):
    import app.routes as routes
    import app.taste_lab as taste_lab

    def offline(accounts):
        raise RuntimeError("taste lab offline")
    monkeypatch.setattr(taste_lab, "snapshots_for_accounts", offline)
    monkeypatch.setattr(routes, "snapshots_for_accounts", offline)
    with _client(tmp_path) as client:
        res = client.get("/api/household/export")
        assert res.status_code == 200
        data = res.json()
        assert data["complete"] is False
        assert set(data["missing"]) == {"taste_lab", "taste_lab_filters"}
        assert "plans" in data


def test_guest_can_clear_ratings_and_prep_votes(tmp_path):
    with _client(tmp_path) as client:
        home = _guest_home(client)
        with connect() as db:
            db.execute("INSERT INTO household_meal_ratings (household_id, recipe_id, rating, updated_at) VALUES (?, 1, 1, 'now')", (home,))
            db.execute("INSERT INTO prep_step_feedback (household_id, recipe_id, step_key, rating, updated_at) VALUES (?, 1, 'k', 1, 'now')", (home,))
            db.commit()
        assert client.post("/api/data/clear", json={"kinds": ["bogus"]}).status_code == 400
        assert client.post("/api/data/clear", json={"kinds": ["meal_ratings"]}).status_code == 200
        with connect() as db:
            assert not db.execute("SELECT 1 FROM household_meal_ratings").fetchone()
            assert db.execute("SELECT 1 FROM prep_step_feedback").fetchone()  # only what was chosen
            assert db.execute("SELECT scope FROM anonymous_taste_history").fetchone()["scope"] == "household"
        assert client.post("/api/data/clear", json={"kinds": ["prep_votes", "taste_lab"]}).status_code == 200
        with connect() as db:
            assert not db.execute("SELECT 1 FROM prep_step_feedback").fetchone()
            assert db.execute("SELECT 1 FROM households WHERE id = ?", (home,)).fetchone()  # the kitchen stays


def test_only_creator_or_admin_clears_household_votes(tmp_path):
    with _client(tmp_path) as client:
        owner = {"email": "own@example.com", "password": "ownerpassword"}
        client.post("/api/auth/signup", json={**owner, "household_name": "Ours"})
        token = client.post("/api/household/invites").json()["token"]
        client.post("/api/auth/logout")
        joined = client.post("/api/household/accept-invite",
                             json={"token": token, "email": "mem@example.com", "password": "memberpassword"})
        assert joined.status_code == 200
        assert client.post("/api/data/clear", json={"kinds": ["meal_ratings"]}).status_code == 400
        assert client.post("/api/data/clear", json={"kinds": ["taste_lab"]}).status_code == 200
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json=owner)
        assert client.post("/api/data/clear", json={"kinds": ["meal_ratings"]}).status_code == 200


def test_guest_can_delete_their_kitchen_from_the_server(tmp_path):
    with _client(tmp_path) as client:
        home = _guest_home(client)
        client.put("/api/household", json={"prefs": {"filters": {"avoids": ["olives"]}}})
        assert client.post("/api/guest/delete-kitchen").status_code == 200
        with connect() as db:
            assert not db.execute("SELECT 1 FROM households WHERE id = ?", (home,)).fetchone()
            assert not db.execute("SELECT 1 FROM guest_sessions").fetchone()
        client.cookies.clear()
        assert "olives" not in json.dumps(client.get("/api/household").json())


def test_signed_in_user_cant_use_guest_delete(tmp_path):
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "acct@example.com", "password": "accountpassword"})
        assert client.post("/api/guest/delete-kitchen").status_code == 400
        assert client.get("/api/auth/me").status_code == 200


def test_inbox_gathers_reports_and_saves_triage(tmp_path):
    with _client(tmp_path) as client:
        client.post("/api/feedback", json={"kind": "bug", "note": "Grocery froze"}, headers={"X-Dinnerdesk-App": "web abc1234"})
        client.post("/api/recipes/1/report", json={"reason": "steps", "note": "Step 3 is missing"})
        with connect() as db:
            home = db.execute("SELECT household_id FROM recipe_reports").fetchone()["household_id"]
            db.execute("INSERT INTO plan_reports (household_id, note, created_at) VALUES (?, 'Too much chicken', 'now')", (home,))
            db.execute("""INSERT INTO prep_step_feedback (household_id, recipe_id, step_key, step_text, rating, reason, updated_at)
                          VALUES (?, 1, 'down', 'Chop onions', -1, 'day_of', 'now'), (?, 1, 'up', 'Make sauce', 1, '', 'now')""",
                       (home, home))
            db.commit()
        page = client.get("/admin/inbox").text
        assert 'aria-label="Hide"' in page and '["photo", "Photo reports"' in page
        data = json.loads(page.split("const DATA = ")[1].split(";\n")[0])
        items = {(i["source"], i["kind"]): i for i in data["items"]}
        assert data["report_reasons"]["recipe"][items[("recipe", "recipe")]["reason"]] == "Steps are wrong or confusing"
        assert items[("recipe", "recipe")]["note"] == "Step 3 is missing"
        # 👍 prep votes only count in the overview; the 👎 is an item.
        assert set(items) == {("feedback", "bug"), ("recipe", "recipe"), ("plan", "plan"), ("prep", "prep")}
        assert data["overview"]["prep_votes"] == {"up": 1, "down": 1, "missing": 0}
        assert items[("prep", "prep")]["reason"] == "Better done day-of"
        assert client.get("/admin/inbox/count").json() == {"new": 4}

        for item in items.values():
            res = client.post(f"/admin/inbox/{item['source']}/{item['id']}", json={"status": "done", "admin_note": "fixed it"})
            assert res.status_code == 200, (item["source"], res.text)
        assert client.get("/admin/inbox/count").json() == {"new": 0}
        data = json.loads(client.get("/admin/inbox").text.split("const DATA = ")[1].split(";\n")[0])
        assert {(i["status"], i["admin_note"]) for i in data["items"]} == {("done", "fixed it")}

        bug = items[("feedback", "bug")]
        assert client.post(f"/admin/inbox/feedback/{bug['id']}",
                           json={"status": "planned", "planned_issue": " 217 "}).status_code == 200
        data = json.loads(client.get("/admin/inbox").text.split("const DATA = ")[1].split(";\n")[0])
        bug = next(i for i in data["items"] if i["source"] == "feedback")
        assert (bug["status"], bug["planned_issue"]) == ("planned", "217")

        assert client.post("/admin/inbox/recipe/999999", json={"status": "done"}).status_code == 404
        assert client.post("/admin/inbox/nope/1", json={"status": "done"}).status_code == 404
        assert client.post(f"/admin/inbox/feedback/{items[('feedback', 'bug')]['id']}", json={"status": "maybe"}).status_code == 400
        # The admin's notes are theirs, not the household's: not in the data export.
        assert "fixed it" not in client.get("/api/household/export").text


def test_inbox_is_admin_only(tmp_path):
    with _client(tmp_path, admin=False) as client:
        assert client.get("/admin/inbox/count").status_code == 403
        assert client.post("/admin/inbox/feedback/1", json={"status": "done"}).status_code == 403


def test_recipe_gallery_keeps_original_and_selects_primary(tmp_path, monkeypatch):
    monkeypatch.setenv('FOOD_DIR', str(tmp_path))
    with _client(tmp_path) as client:
        original = client.patch('/api/recipes/1', json={'photo_data': _upload_photo_data()}).json()['photo_path']
        added = client.post('/api/recipes/1/photos', json={'photo_data': _upload_photo_data('red')})
        assert added.status_code == 200
        first = added.json()
        upload = next(p['path'] for p in first['photos'] if p['path'] != original)
        assert first['photo_path'] == original
        assert len(first['photos']) == 2
        again = client.post('/api/recipes/1/photos', json={'photo_data': _upload_photo_data('blue')}).json()
        assert len(again['photos']) == 3
        selected = client.put('/api/recipes/1/photos/primary', json={'path': upload})
        assert selected.status_code == 200
        detail = client.get('/api/recipes/1').json()
        assert detail['photo_path'] == upload
        assert detail['photos'][0] == {'path': upload, 'primary': True, 'ai': False, 'shared': False,
                                       'tested': False, 'credit': 'Photo uploaded to Dinnerdesk',
                                       'source_url': '', 'uploaded': True}
        assert sum(p['primary'] for p in detail['photos']) == 1
        assert original in {p['path'] for p in detail['photos']}
        card = next(r for r in client.get('/api/recipes').json()['recipes'] if r['id'] == 1)
        assert card['photo_path'] == upload
        copied = client.patch('/api/recipes/1', json={'as_copy': True}).json()
        assert {p['path'] for p in copied['photos']} == {p['path'] for p in detail['photos']}
        assert client.put('/api/recipes/1/photos/primary', json={'path': 'food/not-this-recipe.jpg'}).status_code == 400
        removed = client.request('DELETE', '/api/recipes/1/photos', json={'path': upload})
        assert removed.status_code == 200
        after = removed.json()
        assert upload not in {p['path'] for p in after['photos']}
        assert after['photo_path'] != upload
        assert original in {p['path'] for p in after['photos']}
        gone = client.request('DELETE', '/api/recipes/1/photos', json={'path': upload})
        assert gone.status_code == 400
        assert client.get('/api/recipes/1').json()['photo_path'] != upload


def test_recipe_gallery_permissions_invalid_upload_and_export(tmp_path, monkeypatch):
    monkeypatch.setenv('FOOD_DIR', str(tmp_path))
    with _client(tmp_path, admin=False) as client:
        assert client.post('/api/recipes/1/photos', json={'photo_data': _upload_photo_data()}).status_code == 403
        assert client.put('/api/recipes/1/photos/primary', json={'path': 'food/soup.jpg'}).status_code == 403
        assert client.request('DELETE', '/api/recipes/1/photos', json={'path': 'food/soup.jpg'}).status_code == 403
        assert client.post('/api/recipes/2/photos', json={'photo_data': _upload_photo_data()}).status_code == 404
        own = client.post('/api/recipes', json={'name': 'My gallery'}).json()
        rid = own['id']
        assert client.get(f'/api/recipes/{rid}').json()['photos'] == []
        first = client.post(f'/api/recipes/{rid}/photos', json={'photo_data': _upload_photo_data()}).json()
        assert first['photo_path'] == first['photos'][0]['path']
        assert first['photos'][0]['primary']
        second = client.post(f'/api/recipes/{rid}/photos', json={'photo_data': _upload_photo_data('red')}).json()
        path = next(p['path'] for p in second['photos'] if not p['primary'])
        assert client.put(f'/api/recipes/{rid}/photos/primary', json={'path': path}).json()['photo_path'] == path
        assert client.post(f'/api/recipes/{rid}/photos', json={'photo_data': 'invalid'}).status_code == 400
        assert len(client.get(f'/api/recipes/{rid}').json()['photos']) == 2
        exported = client.get('/api/household/export').json()
        assert len(next(r for r in exported['recipes_you_added'] if r['id'] == rid)['photos']) == 2


SYNC_TOKEN = "t" * 40


def test_catalog_import_clears_admin_flag_once_the_file_matches(tmp_path):
    from app.db.catalog import upsert_catalog_recipe
    with _client(tmp_path) as client:
        assert client.patch('/api/recipes/1', json={'name': 'Better soup'}).status_code == 200
        db = connect()
        report = {}
        upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'cooking_minutes': 20}, {}, report)
        db.commit()
        assert report['conflicts'] == [{'slug': 'soup', 'name': 'Better soup', 'part': 'content', 'fields': ['name']}]
        assert client.get('/api/recipes/1').json()['name'] == 'Better soup'
        report = {}
        upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Better soup', 'servings': 4, 'cooking_minutes': 20}, {}, report)
        db.commit()
        assert report.get('conflicts') is None and report['in_sync'] == [{'slug': 'soup', 'part': 'content'}]
        flags = json.loads(db.execute('SELECT provenance_json FROM recipes WHERE id = 1').fetchone()['provenance_json'])
        assert 'admin_content_edited' not in flags
        # The file leads again: its next change goes straight in.
        upsert_catalog_recipe(db, {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'cooking_minutes': 20}, {})
        db.commit()
        db.close()
        assert client.get('/api/recipes/1').json()['name'] == 'Soup'


def test_admin_ingredients_are_kept_as_typed_for_the_sync(tmp_path):
    with _client(tmp_path) as client:
        saved = client.patch('/api/recipes/1', json={'ingredients': [{'name': 'Yellow Onions', 'quantity': '2'}]})
        assert saved.status_code == 200
        db = connect()
        flags = json.loads(db.execute('SELECT provenance_json FROM recipes WHERE id = 1').fetchone()['provenance_json'])
        db.close()
        assert flags['admin_ingredients'] == [{'name': 'Yellow Onions', 'quantity': '2'}]


def test_catalog_sync_routes_are_off_without_a_token(tmp_path, monkeypatch):
    monkeypatch.delenv('CATALOG_SYNC_TOKEN', raising=False)
    with _client(tmp_path) as client:
        assert client.get('/api/catalog-sync/state').status_code == 404
        monkeypatch.setenv('CATALOG_SYNC_TOKEN', SYNC_TOKEN)
        assert client.get('/api/catalog-sync/state').status_code == 401
        wrong = {'Authorization': 'Bearer ' + 'x' * 40}
        assert client.get('/api/catalog-sync/state', headers=wrong).status_code == 401


def _sync_catalog(tmp_path, monkeypatch, photos):
    """A writable copy of the test catalog, with this recipe_photos.json."""
    import shutil
    from app.domain import recipe_photos
    data = tmp_path / 'catalog'
    shutil.copytree(Path(__file__).parent / 'fixtures' / 'catalog', data)
    (data / 'recipes').mkdir(exist_ok=True)
    (data / 'recipe_photos.json').write_text(json.dumps({'use': photos}))
    monkeypatch.setenv('DINNERDESK_CATALOG_DIR', str(data))
    monkeypatch.setenv('CATALOG_SYNC_TOKEN', SYNC_TOKEN)
    recipe_photos.reload()
    return data, {'Authorization': f'Bearer {SYNC_TOKEN}'}


def test_catalog_sync_state_files_and_import(tmp_path, monkeypatch):
    import hashlib
    from app.domain import recipe_photos
    data, auth = _sync_catalog(tmp_path, monkeypatch, [{'file': 'soup.jpg', 'recipe_id': 77}])
    # An import only keeps a recipe live if its photo is on disk.
    food = tmp_path / 'food'
    food.mkdir()
    (food / 'soup.jpg').write_bytes(b'jpg')
    monkeypatch.setenv('FOOD_DIR', str(food))
    try:
        with _client(tmp_path) as client:
            assert client.patch('/api/recipes/1', json={'name': 'Better soup', 'tags': ['tested']}).status_code == 200
            state = client.get('/api/catalog-sync/state', headers=auth).json()
            soup = next(r for r in state['recipes'] if r['slug'] == 'soup')
            assert soup['admin_edited'] == {'content': True, 'tags': True, 'photo': False, 'retired': False,
                                            'reviewed': False, 'to_edit': False, 'delete_requested': False,
                                            'manual_coming_soon': False, 'cook_priority': False, 'photos_good': False,
                                            'photos_bad': False}
            assert soup['content']['name'] == 'Better soup' and soup['tags'] == ['tested']
            assert state['files']['data/recipe_photos.json'] == hashlib.sha256(
                (data / 'recipe_photos.json').read_bytes()).hexdigest()

            # The repo sends the recipe file with the admin's edit written in.
            body = json.dumps({'slug': 'soup', 'name': 'Better soup', 'servings': 4, 'cooking_minutes': 20,
                               'tags': ['tested'], 'photo_path': 'food/soup.jpg',
                               'instructions_copied_from_third_party': False}).encode()
            sha = hashlib.sha256(body).hexdigest()
            put = client.put('/api/catalog-sync/file', params={'path': 'data/recipes/soup.json', 'sha256': sha},
                             content=body, headers=auth)
            assert put.status_code == 200 and (data / 'recipes' / 'soup.json').read_bytes() == body
            assert client.get('/api/catalog-sync/file', params={'path': 'data/recipes/soup.json'},
                              headers=auth).content == body
            report = client.post('/api/catalog-sync/import', headers=auth).json()
            assert report.get('conflicts') is None
            assert {'slug': 'soup', 'part': 'content'} in report['in_sync']
            assert {'slug': 'soup', 'part': 'tags'} in report['in_sync']
            assert client.get('/api/recipes/1').json()['name'] == 'Better soup'

            refused = [
                ('data/ingredient_normalization_answers.json', b'{}'),  # the server's admin tools own it
                ('data/../escape.json', b'{}'),
                ('food/x.png', b'version https://git-lfs.github.com/spec/v1\n'),
            ]
            for path, content in refused:
                res = client.put('/api/catalog-sync/file', params={'path': path, 'sha256': hashlib.sha256(content).hexdigest()},
                                 content=content, headers=auth)
                assert res.status_code == 400, path
            bad_sum = client.put('/api/catalog-sync/file', params={'path': 'data/x.json', 'sha256': '0' * 64},
                                 content=b'{}', headers=auth)
            assert bad_sum.status_code == 400 and not (data / 'x.json').exists()
    finally:
        monkeypatch.undo()
        recipe_photos.reload()


def test_deleted_catalog_photo_stays_deleted_until_the_list_drops_it(tmp_path, monkeypatch):
    from app.db.catalog import upsert_catalog_recipe
    from app.domain import recipe_photos
    listed = [{'file': '77_a.jpg', 'recipe_id': 77}, {'file': '77_b.jpg', 'recipe_id': 77}]
    data, _auth = _sync_catalog(tmp_path, monkeypatch, listed)
    try:
        with _client(tmp_path) as client:
            db = connect()
            db.execute("UPDATE recipes SET source_url = 'https://example.test/recipes/soup/77', photo_path = 'food/77_a.jpg' WHERE id = 1")
            db.commit()
            paths = [p['path'] for p in client.get('/api/recipes/1').json()['photos']]
            assert paths == ['food/77_a.jpg', 'food/77_b.jpg']
            res = client.request('DELETE', '/api/recipes/1/photos', json={'path': 'food/77_b.jpg'})
            assert res.status_code == 200
            assert [p['path'] for p in res.json()['photos']] == ['food/77_a.jpg']
            recipe = {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'cooking_minutes': 20,
                      'source_url': 'https://example.test/recipes/soup/77', 'photo_path': 'food/77_a.jpg'}
            upsert_catalog_recipe(db, recipe, {})  # the list still has it: it stays hidden
            db.commit()
            assert [p['path'] for p in client.get('/api/recipes/1').json()['photos']] == ['food/77_a.jpg']
            (data / 'recipe_photos.json').write_text(json.dumps({'use': listed[:1]}))
            recipe_photos.reload()
            upsert_catalog_recipe(db, recipe, {})  # the sync took it off the list
            db.commit()
            flags = json.loads(db.execute('SELECT provenance_json FROM recipes WHERE id = 1').fetchone()['provenance_json'])
            db.close()
            assert 'removed_photos' not in flags
    finally:
        monkeypatch.undo()
        recipe_photos.reload()


def test_catalog_sync_merge_writes_admin_edits_into_the_repo_files(tmp_path, monkeypatch):
    from app.domain import recipe_photos
    _data, auth = _sync_catalog(tmp_path, monkeypatch, [])
    try:
        with _client(tmp_path) as client:
            assert client.patch('/api/recipes/1', json={'name': 'Better soup'}).status_code == 200
            repo_file = {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'cooking_minutes': 20,
                         'photo_path': 'food/soup.jpg', 'note': 'only in the repo'}
            res = client.post('/api/catalog-sync/merge', headers=auth,
                              json={'recipes': {'soup': repo_file}, 'photos': {'use': []}})
            assert res.status_code == 200
            out = res.json()
            assert out['changes'] == {'soup': ['name']}
            assert out['recipes']['soup'] == {**repo_file, 'name': 'Better soup'}
            assert client.get('/api/recipes/1').json()['name'] == 'Better soup'  # nothing saved
    finally:
        monkeypatch.undo()
        recipe_photos.reload()


def test_a_proposal_keeps_the_familiar_share_after_this_weeks_meals_move_back():
    from app.routes import _keep_familiar_share
    ranked = [{"id": i, "familiar": i < 4} for i in range(1, 9)]
    # 3 familiar meals first: a plan of 5 keeps 2 of them and fills the rest with new meals.
    assert [m["id"] for m in _keep_familiar_share(ranked, 5)] == [1, 2, 4, 5, 6]
    # Too few new meals left: familiar ones fill in.
    few = [{"id": 1, "familiar": True}, {"id": 2, "familiar": True}, {"id": 3, "familiar": True},
           {"id": 4, "familiar": False}]
    assert [m["id"] for m in _keep_familiar_share(few, 4)] == [1, 2, 3, 4]
    assert [m["id"] for m in _keep_familiar_share(few, 3)] == [1, 2, 4]


def test_admin_removes_a_recipe_from_the_app_and_brings_it_back(tmp_path):
    with _client(tmp_path) as client:
        assert any(r["id"] == 1 for r in client.get("/api/recipes").json()["recipes"])
        gone = client.put("/api/recipes/1/retired", json={"on": True})
        assert gone.status_code == 200 and gone.json()["retired"] is True
        # Hidden from every list, but not deleted: its own page (and any plan using it) still opens.
        assert not any(r["id"] == 1 for r in client.get("/api/recipes").json()["recipes"])
        assert client.get("/api/recipes/1").json()["retired"] is True
        db = connect()
        row = db.execute("SELECT provenance_json FROM recipes WHERE id = 1").fetchone()
        db.close()
        assert json.loads(row["provenance_json"])["admin_retired_edited"] is True  # the sync writes it to the file
        back = client.put("/api/recipes/1/retired", json={"on": False})
        assert back.json()["retired"] is False
        assert any(r["id"] == 1 for r in client.get("/api/recipes").json()["recipes"])


def test_admin_can_edit_private_recipe_drafts_from_files_or_scratch(tmp_path, monkeypatch):
    from shutil import copytree
    from app.assets import catalog_dir
    from app.deps import optional_admin, require_admin

    catalog = tmp_path / "catalog"
    copytree(catalog_dir(), catalog)
    originals = catalog / "recipes" / "originals"
    originals.mkdir(parents=True)
    file = originals / "saved-soup.json"
    source = {"name": "Saved soup", "instructions": ["Original wording."], "ingredients": ["1 onion"],
              "instructions_copied_from_third_party": True}
    file.write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setenv("DINNERDESK_CATALOG_DIR", str(catalog))
    url = "/api/admin/recipe-drafts"
    with _client(tmp_path) as client:
        assert client.put("/api/recipes/1/retired", json={"on": True}).status_code == 200
        listing = client.get(url)
        assert listing.headers["cache-control"] == "no-store"
        rows = {r["name"]: r for r in listing.json()["drafts"]}
        assert rows["Soup"]["recipe_id"] == 1
        assert "Hidden from everyone" in rows["Soup"]["reasons"]
        saved_file = f"{url}/{rows['Saved soup']['key']}"
        assert rows["Saved soup"]["reasons"] == ["Needs rewrite", "Needs photo"]
        draft = client.get(saved_file).json()
        assert draft["instructions"][0]["text"] == "Original wording."
        edited = {"revision": 0, "name": "My revised soup", "servings": 4, "ingredients": draft["ingredients"],
                  "instructions": [{"text": "Cook the onion."}], "tags": [],
                  "instructions_copied_from_third_party": False, "photo_data": _upload_photo_data()}
        saved = client.put(saved_file, json=edited)
        assert saved.status_code == 200
        assert client.put(saved_file, json=edited).status_code == 409
        updated = client.get(saved_file).json()
        assert updated["name"] == "My revised soup" and updated["revision"] == 1
        assert updated["photo_data"].startswith("data:image/jpeg;base64,")
        updated_again = client.put(saved_file, json={**edited, "revision": 1, "tags": ["soup"], "photo_data": None})
        assert updated_again.json()["revision"] == 2
        assert client.get(saved_file).json()["photo_data"] == updated["photo_data"]
        assert json.loads(file.read_text(encoding="utf-8")) == source

        new = client.put(f"{url}/new", json={**edited, "name": "New dish", "photo_data": None})
        assert new.status_code == 200
        new_url = f"{url}/{new.json()['key']}"
        assert client.get(new_url).json()["name"] == "New dish"
        assert client.get("/api/recipes?q=My+revised+soup").json()["recipes"] == []
        assert client.get("/api/recipes?q=New+dish").json()["recipes"] == []

        client.app.dependency_overrides.pop(require_admin)
        client.app.dependency_overrides.pop(optional_admin)
        assert client.get(url).status_code == 403
        assert client.get(saved_file).status_code == 403
        assert client.put(new_url, json=edited).status_code == 403


def test_admin_can_manage_public_ingredient_choices(tmp_path):
    from app.deps import require_admin

    url = "/api/admin/ingredients"
    with _client(tmp_path) as client:
        assert client.post("/api/pantry/items", json={"name": "family spice mix", "have": True}).status_code == 200
        assert client.patch("/api/recipes/1", json={"ingredients": [
            {"name": "garden herb blend", "quantity": "1 tsp"},
        ]}).status_code == 200
        inventory = {item["name"]: item for item in client.get(url).json()["items"]}
        assert "yellow onion" in inventory
        assert "garden herb blend" in inventory
        assert "family spice mix" not in inventory

        item = {"name": "fresh herb blend", "zone": "produce"}
        response = client.post(url, json=item)
        assert response.status_code == 200
        original = response.json()
        assert client.post(url, json=item).status_code == 409
        update = client.put(url, params={"key": original["key"]}, json={"name": "fridge herb blend", "zone": "fridge"})
        assert update.status_code == 200
        target = update.json()
        source = inventory["garden herb blend"]
        extra = client.post(url, json={"name": "chopped herb blend", "zone": "produce",
                                      "quantity_type": "tsp"}).json()
        assert client.post(f"{url}/combine", params={"key": source["key"]}, json={
            "target_key": target["key"], "source_keys": [extra["key"], "missing"],
        }).status_code == 404
        assert {"garden herb blend", "chopped herb blend"} <= {
            entry["name"] for entry in client.get(url).json()["items"]
        }
        assert client.post(f"{url}/combine", params={"key": source["key"]},
                           json={"target_key": target["key"], "source_keys": [extra["key"]]}).status_code == 200
        for old in ("garden herb blend", "fresh herb blend", "chopped herb blend"):
            search = client.get("/api/grocery-items", params={"q": old}).json()
            assert search["items"][0]["name"] == target["name"]
        saved_target = next(entry for entry in client.get(url).json()["items"] if entry["key"] == target["key"])
        assert saved_target["quantity_type"] == "tsp"
        pantry = client.get("/api/pantry/catalog").json()["items"]
        choice = next(item for item in pantry if item["name"] == target["name"])
        assert choice["zone"] == "fridge" and choice["catalog"]

        plan = client.get("/api/plans/current").json()
        assert client.put(f"/api/plans/{plan['id']}/slots",
                          json={"slots": [{"recipe_id": 1, "servings": 4}]}).status_code == 200
        lines = client.get(f"/api/plans/{plan['id']}/grocery").json()["lines"]
        assert any(line["name"] == target["name"] and line["quantity"] == "1 tsp" for line in lines)
        assert client.get("/api/recipes/1").json()["ingredients"][0]["name"] == "garden herb blend"

        assert client.delete(url, params={"key": inventory["yellow onion"]["key"]}).status_code == 200
        assert client.delete(url, params={"key": target["key"]}).status_code == 200
        pantry = client.get("/api/pantry/catalog").json()["items"]
        assert all(item["name"] not in ("yellow onion", target["name"]) for item in pantry if item["catalog"])
        assert any(item["name"] == "family spice mix" and not item["catalog"] for item in pantry)
        assert "garden herb blend" not in {item["name"] for item in client.get(url).json()["items"]}
        client.app.dependency_overrides.pop(require_admin)
        assert client.get(url).status_code == 403
        assert client.post(url, json=item).status_code == 403


def test_catalog_measurement_mismatches_follow_recipe_and_ingredient_edits(tmp_path, monkeypatch):
    from app.db.database import connect
    from app.domain import ingredient_review

    monkeypatch.setattr(ingredient_review, "flagged_recipes_path", lambda _: tmp_path / "flagged.json")

    with _client(tmp_path) as client:
        ingredients_url = "/api/admin/ingredients"
        flags_url = "/api/dev/ingredient-review/flagged"

        def flags():
            response = client.get(flags_url, params={"check_measurements": True})
            assert response.status_code == 200
            return next((group["recipes"] for group in response.json()["reasons"]
                         if group["reason"] == "Ingredient measurement mismatch"), [])

        def save_recipe(quantities):
            response = client.patch("/api/recipes/1", json={"ingredients": [
                {"name": "cilantro", "quantity": quantity} for quantity in quantities
            ]})
            assert response.status_code == 200

        save_recipe(["1 teaspoon", "1/2 cup", "1", "", "2 bunches", "1 teaspoon"])
        assert flags() == []
        item = next(item for item in client.get(ingredients_url).json()["items"]
                    if item["name"] == "cilantro")
        assert client.put(ingredients_url, params={"key": item["key"]}, json={
            "name": "fresh cilantro", "zone": "produce", "quantity_type": "bunches",
        }).status_code == 200

        assert all(group["reason"] != "Ingredient measurement mismatch"
                   for group in client.get(flags_url).json()["reasons"])
        issues = flags()
        assert [issue["raw"] for issue in issues] == ["1 teaspoon", "1/2 cup", "1", ""]
        assert all(issue["recipe_id"] == 1 and issue["ingredient_name"] == "fresh cilantro"
                   for issue in issues)
        assert issues[-1]["note"] == "fresh cilantro uses no measurement. The catalog unit is bunch."

        save_recipe(["1 bunch", "2 bunches"])
        assert flags() == []
        with connect() as db:
            db.execute("UPDATE recipe_ingredients SET quantity = ? WHERE recipe_id = 1 AND sort = 0",
                       ("1 bunch + 1 tsp",))
            db.commit()
        assert [issue["raw"] for issue in flags()] == ["1 bunch + 1 tsp"]


def test_catalog_shows_possible_duplicate_ingredients(tmp_path):
    url = "/api/admin/ingredients"
    with _client(tmp_path) as client:
        names = ["chopped fresh parsley", "chopped parsley for garnish", "parsley flakes"]
        assert client.patch("/api/recipes/1", json={"ingredients": [
            {"name": name, "quantity": "1 tsp"} for name in names
        ]}).status_code == 200
        items = {item["name"]: item for item in client.get(url).json()["items"]}
        assert all(items[name]["duplicate_group"] == "parsley" for name in names[:2])
        assert items["parsley flakes"]["duplicate_group"] != "parsley"

        assert client.post(f"{url}/combine", params={"key": items[names[1]]["key"]},
                           json={"target_key": items[names[0]]["key"]}).status_code == 200
        groups = {item["name"]: item["duplicate_group"] for item in client.get(url).json()["items"]}
        assert names[1] not in groups
        assert list(groups.values()).count("parsley") < sum(
            item["duplicate_group"] == "parsley" for item in items.values()
        )


def test_admin_ingredients_show_recipes_and_editable_quantity_type(tmp_path):
    from app.db.database import connect

    url = "/api/admin/ingredients"
    with _client(tmp_path) as client:
        with connect() as db:
            db.execute(
                "INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity, unit, note, sort) "
                "VALUES (2, 1, '1', '', '', 0)"
            )
            db.commit()
        assert client.patch("/api/recipes/1", json={"ingredients": [
            {"name": "salmon fillets", "quantity": "12 oz"},
            {"name": "garlic", "quantity": "3 cloves"},
            {"name": "garlic", "quantity": "1 clove"},
        ]}).status_code == 200

        payload = client.get(url).json()
        assert any(opt["value"] == "count" and opt["label"] == "# of items" for opt in payload["quantity_types"])
        items = {item["name"]: item for item in payload["items"]}
        salmon = items["salmon fillets"]
        assert salmon["recipes"] == [{"id": 1, "name": "Soup", "quantity": "12 oz"}]
        assert salmon["suggested_quantity_type"] == "oz"
        assert salmon["quantity_type"] == ""
        assert items["garlic"]["recipes"] == [{"id": 1, "name": "Soup", "quantity": "4 cloves"}]
        assert items["garlic"]["suggested_quantity_type"] == "clove"
        # Household recipe #2 ("Secret stew") must never leak into the public catalog list.
        assert items["yellow onion"]["recipes"] == []

        saved = client.put(url, params={"key": salmon["key"]}, json={
            "name": "salmon filets",
            "zone": "fridge",
            "quantity_type": "# of items",
        })
        assert saved.status_code == 200
        assert saved.json()["quantity_type"] == "count"

        # Editing name/zone without quantity_type keeps the saved quantity_type.
        renamed = client.put(url, params={"key": saved.json()["key"]}, json={
            "name": "salmon fillets",
            "zone": "fridge",
        })
        assert renamed.status_code == 200
        assert renamed.json()["quantity_type"] == "count"

        # Combining moves recipe links onto the target ingredient.
        created = client.post(url, json={"name": "wild salmon", "zone": "fridge"}).json()
        assert client.post(f"{url}/combine", params={"key": renamed.json()["key"]},
                           json={"target_key": created["key"]}).status_code == 200

        after = {item["name"]: item for item in client.get(url).json()["items"]}
        assert "salmon fillets" not in after
        wild = after["wild salmon"]
        assert wild["quantity_type"] == "count"
        assert wild["suggested_quantity_type"] == "oz"
        assert wild["recipes"] == [{"id": 1, "name": "Soup", "quantity": "12 oz"}]

        # Clearing quantity_type falls back to the suggestion.
        cleared = client.put(url, params={"key": wild["key"]}, json={
            "name": "wild salmon",
            "zone": "fridge",
            "quantity_type": "",
        })
        assert cleared.status_code == 200 and cleared.json()["quantity_type"] == ""


def test_admin_can_mark_catalog_recipe_coming_soon_and_change_visibility(tmp_path):
    from app.deps import optional_admin

    with _client(tmp_path) as client:
        original = client.get("/api/recipes/1").json()
        soon = client.put("/api/recipes/1/retired", json={"on": False, "coming_soon": True})
        assert soon.status_code == 200
        assert soon.json()["manual_coming_soon"] and not soon.json()["retired"]
        assert client.get("/api/recipes/1").json()["instructions"] == original["instructions"]
        queue = client.get("/api/dev/ingredient-review/flagged").json()["queues"]["coming_soon"]
        assert [item["id"] for item in queue] == [1]

        reviewed = client.put("/api/recipes/1/reviewed", json={"on": True})
        assert reviewed.status_code == 200 and reviewed.json()["reviewed"]
        notes = client.put("/api/recipes/1/dev-notes", json={"text": "Recheck cooking time"})
        assert notes.status_code == 200 and notes.json()["dev_notes"] == "Recheck cooking time"
        with connect() as db:
            db.execute(
                """INSERT INTO household_recipe_edits
                   (household_id, recipe_id, name, ingredients_json, instructions_json, cookware_json, updated_at)
                   VALUES (1, 1, 'Private soup', '[]', '[]', '[]', 'now')"""
            )
            db.commit()
        restored = client.delete("/api/recipes/1/edit")
        assert restored.status_code == 200 and restored.json()["name"] == original["name"]
        assert restored.json()["manual_coming_soon"]

        admin = client.app.dependency_overrides.pop(optional_admin)
        try:
            for query in ("", "?q=Soup"):
                cards = client.get(f"/api/recipes{query}").json()["recipes"]
                assert [card["coming_soon"] for card in cards if card["id"] == 1] == [True]
            assert client.get("/api/recipes/1").status_code == 404
        finally:
            client.app.dependency_overrides[optional_admin] = admin

        hidden = client.put("/api/recipes/1/retired", json={"on": True})
        assert hidden.json()["retired"] and not hidden.json()["manual_coming_soon"]
        assert not any(card["id"] == 1 for card in client.get("/api/recipes").json()["recipes"])
        shown = client.put("/api/recipes/1/retired", json={"on": False})
        assert not shown.json()["retired"]
        cards = client.get("/api/recipes").json()["recipes"]
        assert [card.get("coming_soon", False) for card in cards if card["id"] == 1] == [False]


def test_admin_review_marker_persists_in_lists_and_copies_need_review(tmp_path):
    with _client(tmp_path) as client:
        assert client.get('/api/recipes/1').json()['reviewed'] is False
        marked = client.put('/api/recipes/1/reviewed', json={'on': True})
        assert marked.status_code == 200 and marked.json()['reviewed'] is True
        assert client.get('/api/recipes/1').json()['reviewed'] is True
        rows = client.get('/api/recipes').json()['recipes']
        assert next(r for r in rows if r['id'] == 1)['reviewed'] is True
        copied = client.patch('/api/recipes/1', json={'as_copy': True, 'name': 'New copy'}).json()
        assert copied['reviewed'] is False
        assert client.put(f"/api/recipes/{copied['id']}/reviewed", json={'on': True}).json()['reviewed'] is True
        assert client.put('/api/recipes/1/reviewed', json={'on': False}).json()['reviewed'] is False
        assert client.put('/api/recipes/2/reviewed', json={'on': True}).status_code == 404
        assert client.put('/api/recipes/999999/reviewed', json={'on': True}).status_code == 404


def test_review_marker_is_admin_only_and_cannot_be_forged_as_a_tag(tmp_path):
    with _client(tmp_path, admin=False) as client:
        for on in (True, False):
            assert client.put('/api/recipes/1/reviewed', json={'on': on}).status_code == 403
        own = client.post('/api/recipes', json={'name': 'Ours', 'tags': ['reviewed'], 'reviewed': True}).json()
        assert own['reviewed'] is False
        assert client.put(f"/api/recipes/{own['id']}/reviewed", json={'on': True}).status_code == 403


def test_catalog_review_survives_import_until_sync_matches(tmp_path):
    from app.db.catalog import upsert_catalog_recipe
    with _client(tmp_path) as client:
        assert client.put('/api/recipes/1/reviewed', json={'on': True}).status_code == 200
        incoming = {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'cooking_minutes': 20}
        with connect() as db:
            report = {}
            upsert_catalog_recipe(db, incoming, {}, report)
            db.commit()
            assert any(c['part'] == 'reviewed' for c in report['conflicts'])
        assert client.get('/api/recipes/1').json()['reviewed'] is True
        with connect() as db:
            upsert_catalog_recipe(db, {**incoming, 'reviewed': True}, {})
            db.commit()
            flags = json.loads(db.execute('SELECT provenance_json FROM recipes WHERE id = 1').fetchone()['provenance_json'])
            assert flags.get('admin_reviewed_edited') is not True
        assert client.put('/api/recipes/1/reviewed', json={'on': False}).status_code == 200
        with connect() as db:
            upsert_catalog_recipe(db, {**incoming, 'reviewed': True}, {})
            db.commit()
        assert client.get('/api/recipes/1').json()['reviewed'] is False


def test_admin_recipe_queues_are_reversible_and_preserve_recipes(tmp_path, monkeypatch):
    import app.routes as routes
    monkeypatch.setattr(routes, 'collect_flagged_recipes', lambda root: [
        {'name': 'Soup', 'reason': 'Check amount', 'raw': 'lots', 'source': 'example', 'ingredient_name': 'onion'}])
    monkeypatch.setattr(routes, 'save_flagged_recipes', lambda *args: None)
    with _client(tmp_path) as client:
        endpoint = '/api/dev/ingredient-review/flagged'
        initial = client.get(endpoint).json()
        assert initial['queues'] == {'to_edit': [], 'cook_priority': [], 'photos_good': [], 'photos_bad': [],
                                     'hidden': [], 'coming_soon': [], 'delete_requested': []}
        assert initial['reasons'][0]['recipes'][0]['recipe_id'] == 1
        plan = client.get('/api/plans/current').json()
        assert client.put(f"/api/plans/{plan['id']}/slots", json={'slots': [{'recipe_id': 1, 'servings': 4}]}).status_code == 200
        assert client.put('/api/recipes/1/workflow', json={'to_edit': True}).json()['to_edit'] is True
        assert client.put('/api/recipes/1/workflow', json={'cook_priority': True}).json()['cook_priority'] is True
        assert client.put('/api/recipes/1/workflow', json={'photos_good': True}).json()['photos_good'] is True
        assert client.put('/api/recipes/1/workflow', json={'photos_bad': True}).json()['photos_bad'] is True
        cards = client.get('/api/recipes').json()['recipes']
        assert next(r for r in cards if r['id'] == 1)['to_edit'] is True
        pending = client.put('/api/recipes/1/workflow', json={'delete_requested': True}).json()
        assert pending['delete_requested'] is True and pending['to_edit'] is True
        assert next(r for r in client.get('/api/recipes').json()['recipes'] if r['id'] == 1)['delete_requested']
        assert not pending['retired']
        assert any(r['id'] == 1 for r in client.get('/api/recipes').json()['recipes'])
        assert client.put('/api/recipes/1/retired', json={'on': True}).status_code == 200
        queues = client.get(endpoint).json()['queues']
        assert all([r['id'] for r in queues[key]] == [1]
                   for key in ('to_edit', 'cook_priority', 'photos_good', 'photos_bad', 'hidden', 'delete_requested'))
        assert queues['coming_soon'] == []
        assert not any(r['id'] == 1 for r in client.get('/api/recipes').json()['recipes'])
        assert client.get('/api/recipes/1').status_code == 200
        assert client.get('/api/plans/current').json()['slots'][0]['recipe_id'] == 1
        copied = client.patch('/api/recipes/1', json={'as_copy': True, 'name': 'Independent copy'}).json()
        assert not copied['to_edit'] and not copied['delete_requested'] and not copied['cook_priority']
        assert not copied['photos_good'] and not copied['photos_bad']
        assert client.put('/api/recipes/1/workflow', json={'photos_good': False, 'photos_bad': False}).status_code == 200
        assert client.put('/api/recipes/1/workflow', json={'to_edit': False, 'cook_priority': False, 'delete_requested': False}).status_code == 200
        assert client.put('/api/recipes/1/retired', json={'on': False}).status_code == 200
        assert all(not rows for rows in client.get(endpoint).json()['queues'].values())
        assert any(r['id'] == 1 for r in client.get('/api/recipes').json()['recipes'])


def test_admin_recipe_workflow_enforces_permissions_and_household_privacy(tmp_path, monkeypatch):
    import app.routes as routes
    monkeypatch.setattr(routes, 'collect_flagged_recipes', lambda root: [])
    monkeypatch.setattr(routes, 'save_flagged_recipes', lambda *args: None)
    with _client(tmp_path) as client:
        assert client.put('/api/recipes/2/workflow', json={'to_edit': True}).status_code == 404
        assert client.put('/api/recipes/999999/workflow', json={'delete_requested': True}).status_code == 404
        assert client.put('/api/recipes/1/workflow', json={'retired': True}).status_code == 422
        with connect() as db:
            db.execute('UPDATE recipes SET provenance_json = ? WHERE id = 2',
                       (json.dumps({'to_edit': True, 'delete_requested': True}),))
            db.commit()
        assert all(not rows for rows in client.get('/api/dev/ingredient-review/flagged').json()['queues'].values())
        assert client.put('/api/recipes/1/workflow', json={'to_edit': True}).status_code == 200
        assert client.put('/api/recipes/1/workflow', json={'photos_good': True}).status_code == 200
        overrides = client.app.dependency_overrides.copy()
        client.app.dependency_overrides.clear()
        try:
            assert client.put('/api/recipes/1/workflow', json={'to_edit': False}).status_code == 403
            assert client.get('/api/dev/ingredient-review/flagged').status_code == 403
            ordinary = client.get('/api/recipes/1').json()
            assert 'to_edit' not in ordinary and 'delete_requested' not in ordinary
            assert 'photos_good' not in ordinary and 'photos_bad' not in ordinary
            assert all('to_edit' not in row and 'delete_requested' not in row
                       for row in client.get('/api/recipes').json()['recipes'])
        finally:
            client.app.dependency_overrides.update(overrides)


@pytest.mark.parametrize('field', ['to_edit', 'delete_requested', 'cook_priority', 'photos_good', 'photos_bad'])
def test_admin_workflow_survives_catalog_import_and_clears_synced_flags(tmp_path, field):
    from app.db.catalog import upsert_catalog_recipe
    from app.catalog_sync_routes import _recipe_state
    with _client(tmp_path) as client:
        assert client.put('/api/recipes/1/workflow', json={field: True}).status_code == 200
        incoming = {'slug': 'soup', 'name': 'Soup', 'servings': 4, 'cooking_minutes': 20}
        with connect() as db:
            report = {}
            upsert_catalog_recipe(db, incoming, {}, report)
            db.commit()
            assert any(c['part'] == field for c in report['conflicts'])
            state = _recipe_state(db, db.execute('SELECT * FROM recipes WHERE id = 1').fetchone(), {}, {})
            assert state[field] is True and state['admin_edited'][field] is True
            upsert_catalog_recipe(db, {**incoming, field: True}, {})
            db.commit()
            flags = json.loads(db.execute('SELECT provenance_json FROM recipes WHERE id = 1').fetchone()['provenance_json'])
            assert flags[field] is True and not flags.get(f'admin_{field}_edited')
        assert client.put('/api/recipes/1/workflow', json={field: False}).status_code == 200
        with connect() as db:
            upsert_catalog_recipe(db, {**incoming, field: True}, {})
            db.commit()
        assert client.get('/api/recipes/1').json()[field] is False


@pytest.mark.parametrize("extension", ["png", "jpg"])
def test_tested_photo_duplicate_is_one_overlay_without_mutating_images(tmp_path, monkeypatch, extension):
    from PIL import Image
    from app.domain import recipe_photos
    monkeypatch.setenv('FOOD_DIR', str(tmp_path))
    names = [f'original.{extension}', 'tested-copy.png', 'different.png']
    for name, color in zip(names, ['red', 'red', 'blue']):
        Image.new('RGB', (24, 24), color).save(tmp_path / name)
        monkeypatch.setitem(recipe_photos.USE, name, 77)
    monkeypatch.setitem(recipe_photos.GALLERY, '77', names)
    monkeypatch.setattr(recipe_photos, 'TESTED', {'tested-copy.png'})
    before = {name: (tmp_path / name).read_bytes() for name in names}
    with _client(tmp_path) as client:
        with connect() as db:
            db.execute("UPDATE recipes SET photo_path = ?, source_url = 'https://example.test/recipes/77' WHERE id = 1", (f"food/{names[0]}",))
            db.commit()
        shown = client.get('/api/recipes/1').json()
        assert [photo['path'] for photo in shown['photos']] == [f'food/{names[0]}', 'food/different.png']
        assert shown['photos'][0]['tested'] is True
        marked = client.put('/api/recipes/1/reviewed', json={'on': True}).json()
        assert marked['photo_path'] == shown['photo_path'] and marked['photos'] == shown['photos']
        assert before == {name: (tmp_path / name).read_bytes() for name in names}
        after = client.request('DELETE', '/api/recipes/1/photos', json={'path': shown['photo_path']}).json()
        assert [photo['path'] for photo in after['photos']] == ['food/different.png']
        assert after['photo_path'] == 'food/different.png'
        assert [photo['path'] for photo in client.get('/api/recipes/1').json()['photos']] == ['food/different.png']
        assert before == {name: (tmp_path / name).read_bytes() for name in names}


def test_saving_recipe_step_removals_preserves_remaining_amounts_and_prep(tmp_path):
    with _client(tmp_path) as client:
        steps = [{'text': f'Step {i}', 'ings': f'{i} tbsp olive oil', 'prep': i % 2 == 0} for i in range(1, 11)]
        assert client.patch('/api/recipes/1', json={'instructions': steps}).status_code == 200
        kept = steps[::2]
        saved = client.patch('/api/recipes/1', json={'instructions': kept})
        assert saved.status_code == 200
        actual = client.get('/api/recipes/1').json()['instructions']
        assert len(actual) == 5
        assert [(s['text'], s['ings'], s['prep']) for s in actual] == [(s['text'], s['ings'], s['prep']) for s in kept]
