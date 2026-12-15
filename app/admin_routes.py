"""Admin review pages: plain HTML with the data filled in on the server. Admins only.

Each page in app/admin_pages has `/*DATA*/null` where its data goes. The Inbox and Users pages
save changes on the server. The recipe tags page keeps its review (proposals, reviewed, notes) in
that browser and saves tags to the database with its Save button; Export downloads the review.
The similar recipes page saves in that browser only.
"""
import json
from pathlib import Path

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from app import auth
from app.assets import catalog_dir
from app.db.database import PgConnection, now, transaction
from app.deps import AdminDep, DbDep
from app.domain.recipe_photos import usable_photo
from app.domain.report_options import ReportCatalog
from app.domain.taste_rank import learn
from app.routes import _app_versions, set_catalog_tags
from app.mailer import mail_ready, reset_link, send_reset_email, send_verify_email, verify_link

router = APIRouter()
PAGES = Path(__file__).resolve().parent / "admin_pages"
VOCABULARY = Path(__file__).resolve().parent / "domain" / "recipe_tag_vocabulary.json"

# Same vocabulary as client report models; missing-step reports are a separate action.
PREP_REASONS = {**ReportCatalog.labels("prep"), "missing": "Missing prep step"}


def _page(name: str, data: dict) -> HTMLResponse:
    payload = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    html = (PAGES / f"{name}.html").read_text().replace("/*DATA*/null", payload)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


def _has_account_sql(alias: str) -> str:
    return f"EXISTS (SELECT 1 FROM users u WHERE u.household_id = {alias}.household_id)"


def _variant_review() -> dict:
    # No similar-recipe scan on the server yet, so there's nothing to review.
    return {"groups": [], "source": {"groups": []}}


def _recipe_tags(db: PgConnection) -> dict:
    tags: dict[int, list[str]] = {}
    for r in db.execute("SELECT recipe_id, tag FROM recipe_tags ORDER BY tag"):
        tags.setdefault(r["recipe_id"], []).append(r["tag"])
    recipes, ids = [], {}
    for r in db.execute(
        "SELECT id, slug, name, cooking_minutes, photo_path, parent_recipe_id, provenance_json"
        " FROM recipes WHERE household_id IS NULL ORDER BY name"
    ):
        if json.loads(r["provenance_json"] or "{}").get("retired"):
            continue
        ids[r["slug"]] = r["id"]
        photo = usable_photo(r["photo_path"], r["id"], r["parent_recipe_id"])
        recipes.append({"id": r["id"], "slug": r["slug"], "name": r["name"], "minutes": r["cooking_minutes"],
                        "photo": photo if not photo or photo.startswith(("/", "http")) else f"/{photo}",
                        "tags": tags.get(r["id"], [])})
    # Proposed dimensional tags aren't in the database yet. The AI sweep writes them next to the
    # catalog, keyed by slug since catalog ids differ between databases.
    path = catalog_dir() / "recipe_tag_suggestions.json"
    proposed = json.loads(path.read_text())["suggestions"] if path.is_file() else []
    suggestions = [{**s, "recipe_id": ids[s["slug"]]} for s in proposed if s["slug"] in ids]
    vocabulary = json.loads(VOCABULARY.read_text())["dimensions"]
    return {"recipes": recipes, "suggestions": suggestions, "vocabulary": vocabulary, "source": "live"}


def _taste_activity(db: PgConnection, user_id: int | None = None) -> dict:
    if not db.execute("SELECT to_regclass('taste_people') IS NOT NULL AS present").fetchone()["present"]:
        return {}
    account_filter = " AND u.id = ?" if user_id is not None else ""
    params = (user_id,) if user_id is not None else ()
    sessions = {
        r["id"]: r["n"]
        for r in db.execute(f"""SELECT u.id, COUNT(s.id) AS n FROM taste_people p
            JOIN users u ON u.id::text = p.account_id
            JOIN taste_sessions s ON s.person_id = p.id
            WHERE TRUE{account_filter} GROUP BY u.id""", params)
    }
    snapshots = defaultdict(list)
    for r in db.execute(f"""SELECT u.id, e.body FROM taste_events e
        JOIN taste_sessions s ON s.id = e.session_id
        JOIN taste_people p ON p.id = s.person_id
        JOIN users u ON u.id::text = p.account_id
        WHERE e.kind = 'snapshot'{account_filter} ORDER BY e.id""", params):
        snapshot = json.loads(r["body"])
        if isinstance(snapshot, dict):
            snapshot["account_id"] = str(r["id"])
            snapshots[r["id"]].append(snapshot)
    return {uid: (count, learn(snapshots[uid], [])) for uid, count in sessions.items()}


def _users(db: PgConnection, me) -> dict:
    sessions: dict[int, list] = {}
    # Expired sessions linger until their token is next used; they aren't signed in.
    for r in db.execute("SELECT token, user_id, created_at, expires_at, device FROM sessions WHERE expires_at > ?"
                        " ORDER BY created_at DESC", (now(),)):
        sessions.setdefault(r["user_id"], []).append({"id": auth.session_id(r["token"]), "created_at": r["created_at"],
                                                      "expires_at": r["expires_at"], "device": r["device"]})
    activity = {
        uid: {"taste_sessions": count, "taste_likes": len(votes.liked) + len(votes.plan_liked),
              "taste_dislikes": len(votes.passed)}
        for uid, (count, votes) in _taste_activity(db).items()
    }
    empty_activity = {"taste_sessions": 0, "taste_likes": 0, "taste_dislikes": 0}
    users = [
        {"id": r["id"], "login": r["email"], "has_email": auth.has_email(r["email"]),
         "recovery_email": r["recovery_email"], "verified_at": r["email_verified_at"],
         "household_id": r["household_id"], "household_name": r["household_name"], "role": r["household_role"],
         "failed_attempts": r["failed_attempts"], "locked_until": r["locked_until"], "created_at": r["created_at"],
         # Accounts from before last seen was kept fall back to their newest sign-in.
         "last_seen": r["last_seen_at"] or max((x["created_at"] for x in sessions.get(r["id"], [])), default=None),
         "admin": auth.is_admin(r), "super": auth.is_admin_email(r["email"]), "sessions": sessions.get(r["id"], []),
         **activity.get(r["id"], empty_activity)}
        for r in db.execute("""SELECT u.*, h.name AS household_name FROM users u
                               JOIN households h ON h.id = u.household_id ORDER BY u.id""")
    ]
    log = [dict(r) for r in db.execute(
        "SELECT admin_user_id, admin_label, target_user_id, target_label, action, detail, created_at"
        " FROM admin_actions ORDER BY id DESC LIMIT 500")]
    return {"users": users, "log": log, "now": now(), "mail": mail_ready(), "me": me["user_id"],
            "super": auth.is_admin_email(me["email"])}


# Admin wording for errors; app/auth_routes.py ERROR_MESSAGES speaks to the account's owner.
USER_ERRORS = {
    "invalid_email": "Enter a valid email address.",
    "invalid_username": "Usernames are 3 to 30 letters, numbers, dots, dashes or underscores. "
                        "Only username accounts have a recovery email.",
    "password_too_short": "Password must be at least 8 characters.",
    "email_taken": "Another account already uses that email or username.",
    "not_found": "No such account or household.",
    "already_member": "They're already in that household.",
    "successor_required": "They own a household others are in. Make someone else its owner first.",
    "invalid_role": "Choose owner, admin or member.",
    "too_many": "Already sent 3 this hour. Try again later.",
    "email_unverified": "Confirm their email before sending a password reset.",
    "super_admin": "The super admin is set by ADMIN_EMAIL on the server, not here.",
}

# What the admin log says each action did. Passwords and tokens are never logged.
LOG_TEXT = {
    "password": lambda b: "set a new password", "unlock": lambda b: "cleared the lockout",
    "send-reset": lambda b: "emailed a reset link", "resend-confirmation": lambda b: "emailed a confirm link",
    "login": lambda b: f"changed sign-in to {b.get('login')}",
    "recovery-email": lambda b: f"set recovery email to {b.get('email')}" if b.get("email") else "removed the recovery email",
    "end-sessions": lambda b: "signed out one session" if b.get("session") else "signed out everywhere",
    "reset-taste": lambda b: "reset Taste Lab",
    "household": lambda b: f"moved to household h{b['household_id']}" if b.get("household_id") else "gave them their own household",
    "role": lambda b: f"set household role to {b.get('role')}",
    "site-admin": lambda b: "made them an admin" if b.get("admin") else "removed admin",
}


def _email(make, send) -> None:
    """Make a one-time link and email it. Email being down, or too many this hour, says so."""
    if not mail_ready():
        raise HTTPException(503, {"error": "mail", "detail": "mail_unavailable",
                                  "message": "Email isn't set up on this server (RESEND_API_KEY, MAIL_FROM, PUBLIC_URL)."})
    made = make()
    if not made:
        raise auth.AuthError("too_many")
    to, token = made
    try:
        send(to, token)
    except Exception:
        raise HTTPException(503, {"error": "mail", "detail": "mail_unavailable", "message": "The email didn't send."})


INBOX_STATUSES = ("new", "planned", "done", "declined")
# Each Inbox source: its table and how one item is found. Prep items are keyed household:recipe:step.
INBOX_SOURCES = {
    "feedback": ("feedback", "id = ?"),
    "crash": ("client_errors", "id = ?"),
    "recipe": ("recipe_reports", "id = ?"),
    "ingredient": ("ingredient_reports", "id = ?"),
    "plan": ("plan_reports", "id = ?"),
    "prep": ("prep_step_feedback", "household_id = ? AND recipe_id = ? AND step_key = ?"),
}
# Prep votes worth a look: 👎 and steps the cook said were missing. 👍 only feed the counts.
PREP_ISSUE = "(rating < 0 OR reason = 'missing')"


def _since(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


def _inbox_new(db: PgConnection) -> int:
    return db.execute(f"""SELECT
        (SELECT COUNT(*) FROM feedback WHERE status = 'new') + (SELECT COUNT(*) FROM client_errors WHERE status = 'new') +
        (SELECT COUNT(*) FROM recipe_reports WHERE status = 'new') +
        (SELECT COUNT(*) FROM plan_reports WHERE status = 'new') +
        (SELECT COUNT(*) FROM ingredient_reports WHERE status = 'new') +
        (SELECT COUNT(*) FROM prep_step_feedback WHERE status = 'new' AND {PREP_ISSUE}) AS n""").fetchone()["n"]


def _inbox(db: PgConnection) -> dict:
    """Everything people sent in, one list: bugs and ideas, recipe and plan reports, prep votes."""
    who = lambda r: {"household_id": r["household_id"], "household_name": r["household_name"],
                     "email": r["email"], "guest": not r["has_account"]}
    feedback = [{**dict(r), "snapshot": json.loads(r["snapshot_json"] or "{}")} for r in db.execute(
        f"""SELECT f.*, h.name AS household_name, u.email, {_has_account_sql("f")} AS has_account FROM feedback f
            LEFT JOIN households h ON h.id = f.household_id LEFT JOIN users u ON u.id = f.user_id""")]
    versions = _app_versions(feedback)
    items = [{"source": "feedback", "id": r["id"], "kind": "bug" if r["kind"] == "bug" else "idea",
              "status": r["status"], "admin_note": r["admin_note"], "planned_issue": r["planned_issue"], "created_at": r["created_at"], "note": r["note"],
              **who(r), **versions[r["id"]], "screen": r["snapshot"].get("screen", ""),
              "user_agent": r["snapshot"].get("user_agent", ""), "user_id": r["user_id"],
              # Reports from before the device was saved get it from their browser text.
              "device": r["snapshot"].get("device") or auth.describe_device(r["snapshot"].get("user_agent", ""),
                                                                           r["snapshot"].get("app", "")),
              "settings": r["snapshot"].get("settings"), "pages": r["snapshot"].get("pages", []),
              "errors": r["snapshot"].get("errors", []),
              "screenshots": [f"/api/dev/feedback/{r['id']}/screenshots/{i}"
                              for i in range(len(r["snapshot"].get("screenshots") or []))]}
             for r in feedback]
    crashes = [{**dict(r), "snapshot": json.loads(r["snapshot_json"] or "{}")} for r in db.execute(
        f"""SELECT c.*, h.name AS household_name, u.email, {_has_account_sql("c")} AS has_account
            FROM client_errors c LEFT JOIN households h ON h.id = c.household_id
            LEFT JOIN users u ON u.id = c.user_id""")]
    items += [{"source": "crash", "id": r["id"], "kind": "crash", "status": r["status"],
               "admin_note": r["admin_note"], "planned_issue": r["planned_issue"],
               "created_at": r["created_at"], "last_seen_at": r["last_seen_at"], "seen": r["seen"],
               "note": r["message"], "message": r["message"], "stack": r["snapshot"].get("stack", ""),
               **who(r), "user_id": r["user_id"], "screen": r["screen"],
               "version": r["snapshot"].get("app") or "unknown", "behind": "",
               "user_agent": r["snapshot"].get("user_agent", ""),
               "device": r["snapshot"].get("device") or auth.describe_device(
                   r["snapshot"].get("user_agent", ""), r["snapshot"].get("app", "")),
               "settings": r["snapshot"].get("settings"), "pages": r["snapshot"].get("pages", []),
               "errors": r["snapshot"].get("errors", []), "screenshots": []}
              for r in crashes]
    items += [{"source": "recipe", "id": r["id"], "kind": "recipe", "status": r["status"], "admin_note": r["admin_note"], "planned_issue": r["planned_issue"],
               "created_at": r["created_at"], "note": r["note"], **who(r), "reason": r["reason"],
               "recipe_id": r["recipe_id"], "recipe_name": r["recipe_name"],
               "snapshot": json.loads(r["snapshot_json"] or "{}")}
              for r in db.execute(
                  f"""SELECT p.*, h.name AS household_name, rc.name AS recipe_name, NULL AS email,
                             {_has_account_sql("p")} AS has_account
                      FROM recipe_reports p LEFT JOIN households h ON h.id = p.household_id
                      LEFT JOIN recipes rc ON rc.id = p.recipe_id""")]
    items += [{"source": "ingredient", "id": r["id"], "kind": "ingredient", "status": r["status"], "admin_note": r["admin_note"],
               "planned_issue": r["planned_issue"], "created_at": r["created_at"], "note": r["note"], **who(r),
               "reason": r["reason"], "item_name": r["item_name"], "ingredient_id": r["ingredient_id"],
               "snapshot": json.loads(r["snapshot_json"] or "{}")}
              for r in db.execute(
                  f"""SELECT p.*, h.name AS household_name, NULL AS email, {_has_account_sql("p")} AS has_account
                      FROM ingredient_reports p LEFT JOIN households h ON h.id = p.household_id""")]
    items += [{"source": "plan", "id": r["id"], "kind": "plan", "status": r["status"], "admin_note": r["admin_note"], "planned_issue": r["planned_issue"],
               "created_at": r["created_at"], "note": r["note"], **who(r), "plan_id": r["plan_id"],
               "snapshot": json.loads(r["snapshot_json"] or "{}")}
              for r in db.execute(
                  f"""SELECT p.*, h.name AS household_name, NULL AS email, {_has_account_sql("p")} AS has_account
                      FROM plan_reports p LEFT JOIN households h ON h.id = p.household_id""")]
    items += [{"source": "prep", "id": f"{r['household_id']}:{r['recipe_id']}:{r['step_key']}", "kind": "prep",
               "status": r["status"], "admin_note": r["admin_note"], "planned_issue": r["planned_issue"], "created_at": r["updated_at"], "note": r["note"],
               **who(r), "missing": r["reason"] == "missing",
               "reason": "" if r["reason"] == "missing" else PREP_REASONS.get(r["reason"], r["reason"]),
               "step": r["step_text"], "task": r["category"], "suggested_by_app": bool(r["auto"]),
               "recipe_id": r["recipe_id"], "recipe_name": r["recipe_name"]}
              for r in db.execute(
                  f"""SELECT f.*, r.name AS recipe_name, h.name AS household_name, NULL AS email,
                             {_has_account_sql("f")} AS has_account
                      FROM prep_step_feedback f JOIN recipes r ON r.id = f.recipe_id
                      LEFT JOIN households h ON h.id = f.household_id WHERE {PREP_ISSUE.replace("rating", "f.rating").replace("reason", "f.reason")}""")]
    # Who sent each one: their account when signed in, and everyone who shares that kitchen.
    accounts: dict[int, list] = {}
    logins = {}
    for r in db.execute("SELECT id, email, household_id FROM users ORDER BY id"):
        accounts.setdefault(r["household_id"], []).append({"id": r["id"], "login": r["email"]})
        logins[r["id"]] = r["email"]
    for item in items:
        snap = item.get("snapshot") or {}
        if item["source"] in ("recipe", "plan", "ingredient"):
            item.update(user_id=snap.get("user_id"), device=snap.get("device", ""), settings=snap.get("settings"))
        item["email"] = logins.get(item.get("user_id")) or item["email"]
        item["household_accounts"] = accounts.get(item["household_id"], [])
    items.sort(key=lambda i: str(i["created_at"] or ""), reverse=True)
    week = _since(7)
    votes = db.execute("""SELECT COUNT(*) FILTER (WHERE rating > 0 AND reason <> 'missing') AS up,
                                 COUNT(*) FILTER (WHERE rating < 0) AS down,
                                 COUNT(*) FILTER (WHERE reason = 'missing') AS missing FROM prep_step_feedback""").fetchone()
    overview = {
        "signups_week": db.execute("SELECT COUNT(*) AS n FROM users WHERE created_at > ?", (week,)).fetchone()["n"],
        "active_week": db.execute("SELECT COUNT(*) AS n FROM users WHERE last_seen_at > ?", (week,)).fetchone()["n"],
        "accounts": db.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"],
        "locked": db.execute("SELECT COUNT(*) AS n FROM users WHERE locked_until > ?", (now(),)).fetchone()["n"],
        "prep_votes": dict(votes),
        "prep_by_reason": {PREP_REASONS.get(r["reason"], r["reason"] or "No reason given"): r["n"] for r in db.execute(
            "SELECT reason, COUNT(*) AS n FROM prep_step_feedback WHERE rating < 0 GROUP BY reason ORDER BY n DESC")},
        "prep_by_task": {r["task"]: {"up": r["up"], "down": r["down"]} for r in db.execute(
            """SELECT COALESCE(NULLIF(category, ''), '(no task)') AS task,
                      COUNT(*) FILTER (WHERE rating > 0 AND reason <> 'missing') AS up, COUNT(*) FILTER (WHERE rating < 0) AS down
               FROM prep_step_feedback GROUP BY 1 ORDER BY 3 DESC, 2 DESC""")},
    }
    return {"items": items, "overview": overview, "now": now(),
            "report_reasons": {kind: ReportCatalog.labels(kind) for kind in ("recipe", "ingredient")}}


@router.get("/admin/inbox/count")
def inbox_count(_admin=AdminDep, db: PgConnection = DbDep):
    """New items waiting in the Inbox, for the badge on its link."""
    return JSONResponse({"new": _inbox_new(db)}, headers={"Cache-Control": "no-store"})


@router.post("/admin/inbox/{source}/{item_id}")
def inbox_update(source: str, item_id: str, body: dict, _admin=AdminDep, db: PgConnection = DbDep):
    """Set an Inbox item's status, the admin's note, and/or the issue # it's tracked in."""
    if source not in INBOX_SOURCES:
        raise HTTPException(404, {"error": "not_found", "detail": "inbox source"})
    table, where = INBOX_SOURCES[source]
    key = item_id.split(":", 2) if source == "prep" else [item_id]
    if len(key) != where.count("?"):
        raise HTTPException(404, {"error": "not_found", "detail": "inbox item"})
    changes = {}
    if "status" in body:
        if body["status"] not in INBOX_STATUSES:
            raise HTTPException(400, {"error": "invalid", "detail": "status", "message": "Unknown status."})
        changes["status"] = body["status"]
    if "admin_note" in body:
        changes["admin_note"] = str(body["admin_note"] or "")[:5000]
    if "planned_issue" in body:
        changes["planned_issue"] = str(body["planned_issue"] or "").strip()[:200]
    if source == "feedback" and changes:
        changes["updated_at"] = now()
    if not changes:
        raise HTTPException(400, {"error": "invalid", "detail": "empty", "message": "Nothing to change."})
    if not db.execute(f"SELECT 1 FROM {table} WHERE {where}", key).fetchone():
        raise HTTPException(404, {"error": "not_found", "detail": "inbox item"})
    sets = ", ".join(f"{k} = ?" for k in changes)
    db.execute(f"UPDATE {table} SET {sets} WHERE {where}", (*changes.values(), *key))
    db.commit()
    return {"ok": True}


@router.get("/admin/users/{user_id}/taste")
def user_taste(user_id: int, _admin=AdminDep, db: PgConnection = DbDep):
    if not db.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
        raise HTTPException(404, {"error": "not_found", "detail": "account"})
    activity = _taste_activity(db, user_id).get(user_id)
    ratings = []
    if activity:
        _, votes = activity
        recipe_ids = sorted(votes.liked | votes.plan_liked | votes.passed)
        names = {
            str(r["id"]): r["name"] for r in db.execute(
                "SELECT id, name FROM recipes WHERE id::text = ANY(?)", (recipe_ids,))
        }
        ratings = [{"recipe_id": rid, "name": names.get(rid), "liked": rid not in votes.passed}
                   for rid in recipe_ids]
        ratings.sort(key=lambda rating: (not rating["liked"], (rating["name"] or "").casefold()))
    return JSONResponse({"ratings": ratings}, headers={"Cache-Control": "no-store"})


@router.post("/admin/users/{user_id}/{action}")
def user_action(user_id: int, action: str, body: dict, admin=AdminDep, db: PgConnection = DbDep):
    """One change to one account, from the Users page. Only the super admin can change admins
    (other than themselves) or who is one. Each change goes in the admin log."""
    target = db.execute("SELECT id, email, site_admin FROM users WHERE id = ?", (user_id,)).fetchone()
    is_super = auth.is_admin_email(admin["email"])
    affected = [target] if target else []
    if target and action == "role" and body.get("role") == "owner":
        # Making someone owner demotes the household's current owner too.
        affected += db.execute("""SELECT o.id, o.email, o.site_admin FROM users o JOIN users t ON t.household_id = o.household_id
                                  WHERE t.id = ? AND o.household_role = 'owner'""", (user_id,)).fetchall()
    protected = [a for a in affected if auth.is_admin(a) and a["id"] != admin["user_id"]]
    if target and not is_super and (action == "site-admin" or protected):
        raise HTTPException(403, {"error": "forbidden", "detail": "super_admin_only",
                                  "message": "Only the super admin can change admins."})
    actions = {
        "site-admin": lambda: auth.admin_set_site_admin(db, user_id, bool(body.get("admin"))),
        "password": lambda: auth.admin_set_password(db, user_id, str(body.get("password") or "")),
        "unlock": lambda: auth.admin_unlock(db, user_id),
        "send-reset": lambda: _email(lambda: auth.admin_send_reset(db, user_id),
                                     lambda to, token: send_reset_email(to, reset_link(token))),
        "resend-confirmation": lambda: _email(lambda: auth.admin_resend_confirmation(db, user_id),
                                              lambda to, token: send_verify_email(to, verify_link(token))),
        "login": lambda: auth.admin_set_login(db, user_id, str(body.get("login") or "")),
        "recovery-email": lambda: auth.admin_set_recovery_email(db, user_id, str(body.get("email") or "")),
        "end-sessions": lambda: auth.admin_end_sessions(db, user_id, body.get("session")),
        "reset-taste": lambda: auth.admin_reset_taste(db, user_id),
        "household": lambda: auth.admin_move_user(
            db, user_id, None if body.get("household_id") in (None, "") else int(body["household_id"])),
        "role": lambda: auth.admin_set_role(db, user_id, str(body.get("role") or "")),
    }
    if action not in actions:
        raise HTTPException(404, {"error": "not_found", "detail": "admin action"})
    try:
        actions[action]()
    except auth.AuthError as e:
        db.rollback()
        raise HTTPException(400, {"error": "auth", "detail": e.detail,
                                  "message": USER_ERRORS.get(e.detail, "Something went wrong.")})
    except ValueError:
        db.rollback()
        raise HTTPException(400, {"error": "auth", "detail": "not_found", "message": USER_ERRORS["not_found"]})
    auth.log_admin_action(db, admin, user_id, action, LOG_TEXT[action](body))
    return {"ok": True}


@router.post("/admin/recipe-tags")
def save_recipe_tags(body: dict, _admin=AdminDep, db: PgConnection = DbDep):
    """Save tags from the recipe tags page: {"recipes": [{"id": 12, "tags": ["Thai", ...]}]}.
    Each listed catalog recipe's tags are replaced for everyone. All or nothing."""
    items = body.get("recipes")
    if not isinstance(items, list) or not all(
        isinstance(i, dict) and isinstance(i.get("id"), int) and isinstance(i.get("tags"), list) for i in items
    ):
        raise HTTPException(400, {"error": "bad_request", "detail": "recipes",
                                  "message": "Send recipes as a list of {id, tags}."})
    saved = {}
    with transaction(db):
        for item in items:
            row = db.execute("SELECT * FROM recipes WHERE id = ? AND household_id IS NULL", (item["id"],)).fetchone()
            if not row:
                raise HTTPException(404, {"error": "not_found", "detail": "recipe",
                                          "message": f"Recipe {item['id']} is not in the catalog."})
            saved[str(row["id"])] = set_catalog_tags(db, row, item["tags"])
    return {"ok": True, "recipes": saved}


@router.get("/admin/{name}", response_class=HTMLResponse)
def admin_page(name: str, admin=AdminDep, db: PgConnection = DbDep):
    if name == "variant-review":
        return _page("variant_review", _variant_review())
    if name == "recipe-tags":
        return _page("recipe_tags", _recipe_tags(db))
    if name == "users":
        return _page("users", _users(db, admin))
    if name == "inbox":
        return _page("inbox", _inbox(db))
    raise HTTPException(404, {"error": "not_found", "detail": "admin page"})
