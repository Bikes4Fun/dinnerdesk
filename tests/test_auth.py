from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import SESSION_COOKIE
from app.db.database import connect, init_db
from app.main import create_app


def _client(tmp_path: Path) -> TestClient:
    db = connect()
    init_db(db)
    db.close()
    return TestClient(create_app())


def test_signup_login_me_logout(tmp_path):
    with _client(tmp_path) as client:
        res = client.post(
            "/api/auth/signup",
            json={
                "email": "you@example.com",
                "password": "correct horse battery staple",
                "household_name": "Our house",
            },
        )
        assert res.status_code == 200
        assert SESSION_COOKIE in res.cookies
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["household_id"] == 1
        assert me.json()["email"] == "you@example.com"
        assert me.json()["admin"] is False
        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").status_code == 401
        bad = client.post(
            "/api/auth/login",
            json={"email": "you@example.com", "password": "wrongwrong"},
        )
        assert bad.status_code == 401
        ok = client.post(
            "/api/auth/login",
            json={
                "email": "you@example.com",
                "password": "correct horse battery staple",
            },
        )
        assert ok.status_code == 200
        assert client.get("/api/auth/me").status_code == 200


def test_guest_access_remains_available_when_auth_required_env_set(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    with _client(tmp_path) as client:
        res = client.get("/api/auth/status")
        assert res.json()["required"] is False
        assert client.get("/api/recipes").status_code == 200
        client.post(
            "/api/auth/signup",
            json={
                "email": "need@example.com",
                "password": "correct horse battery staple",
                "household_name": "House",
            },
        )
        assert client.get("/api/recipes").status_code == 200


def test_auth_status_not_required_by_default(tmp_path):
    with _client(tmp_path) as client:
        res = client.get("/api/auth/status")
        assert res.status_code == 200
        body = res.json()
        assert body["required"] is False
        assert body["authenticated"] is False
        assert body["admin"] is False


def test_auth_required_ignores_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/dinnerdesk")
    monkeypatch.delenv("AUTH_REQUIRED", raising=False)
    from app.deps import auth_required

    assert auth_required() is False


def test_admin_flag_for_tagged_emails(tmp_path):
    with _client(tmp_path) as client:
        client.post(
            "/api/auth/signup",
            json={
                "email": "admin@example.test",
                "password": "correct horse battery staple",
                "household_name": "Dev",
            },
        )
        me = client.get("/api/auth/me").json()
        assert me["admin"] is True
        assert client.get("/api/auth/status").json()["admin"] is True


def test_lockout_after_five_failures(tmp_path):
    with _client(tmp_path) as client:
        client.post(
            "/api/auth/signup",
            json={
                "email": "lock@example.com",
                "password": "correct horse battery staple",
                "household_name": "House",
            },
        )
        client.post("/api/auth/logout")
        for _ in range(5):
            bad = client.post(
                "/api/auth/login",
                json={"email": "lock@example.com", "password": "wrongwrong"},
            )
            assert bad.status_code == 401
        locked = client.post(
            "/api/auth/login",
            json={"email": "lock@example.com", "password": "wrongwrong"},
        )
        assert locked.status_code == 423
        assert locked.json()["detail"] == "account_locked"


def test_change_password_and_logout_everywhere(tmp_path):
    with _client(tmp_path) as client:
        client.post(
            "/api/auth/signup",
            json={
                "email": "pw@example.com",
                "password": "oldoldold",
                "household_name": "House",
            },
        )
        changed = client.post(
            "/api/auth/change-password",
            json={"current_password": "oldoldold", "new_password": "newnewnew"},
        )
        assert changed.status_code == 200
        assert client.get("/api/auth/me").status_code == 200
        client.post("/api/auth/logout-everywhere")
        assert client.get("/api/auth/me").status_code == 401
        ok = client.post(
            "/api/auth/login",
            json={"email": "pw@example.com", "password": "newnewnew"},
        )
        assert ok.status_code == 200


def test_invite_joins_same_household(tmp_path):
    with _client(tmp_path) as client:
        client.post(
            "/api/auth/signup",
            json={
                "email": "owner@example.com",
                "password": "correct horse battery staple",
                "household_name": "The Martins",
            },
        )
        hid = client.get("/api/auth/me").json()["household_id"]
        only = client.get("/api/household/members").json()["members"]
        assert len(only) == 1
        gone = client.delete(f"/api/household/members/{only[0]['id']}")
        assert gone.status_code == 400
        token = client.post("/api/household/invites").json()["token"]
        preview = client.get(f"/api/household/invites/{token}")
        assert preview.json()["household_name"] == "The Martins"
        client.post("/api/auth/logout")
        accepted = client.post(
            "/api/household/accept-invite",
            json={
                "token": token,
                "email": "guest@example.com",
                "password": "guestguest",
            },
        )
        assert accepted.status_code == 200
        assert client.get("/api/auth/me").json()["household_id"] == hid
        reused = client.post(
            "/api/household/accept-invite",
            json={
                "token": token,
                "email": "other@example.com",
                "password": "guestguest",
            },
        )
        assert reused.status_code == 400
        assert reused.json()["detail"] == "invite_used"


def test_existing_account_accepts_invite_while_signed_out(tmp_path):
    guest = {"email": "guest@example.com", "password": "guestguest"}
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={**guest, "household_name": "Guest solo"})
        old = client.get("/api/auth/me").json()["household_id"]
        client.post("/api/auth/logout")
        client.post("/api/auth/signup", json={"email": "owner@example.com", "password": "correct horse battery staple", "household_name": "The Martins"})
        hid = client.get("/api/auth/me").json()["household_id"]
        token = client.post("/api/household/invites").json()["token"]
        client.post("/api/auth/logout")

        taken = client.post("/api/household/accept-invite", json={**guest, "token": token})
        assert taken.json()["detail"] == "email_taken"
        wrong = client.post("/api/household/accept-invite", json={**guest, "password": "nopenope", "token": token, "existing": True})
        assert wrong.json()["detail"] == "invalid_credentials"
        body = {**guest, "token": token, "existing": True}
        preview = client.post("/api/household/accept-invite/review", json=body).json()
        joined = client.post("/api/household/accept-invite", json={**body, "revision": preview["revision"]})
        assert joined.status_code == 200
        assert client.get("/api/auth/me").json()["household_id"] == hid
        assert len(client.get("/api/household/members").json()["members"]) == 2
        assert old != hid
        reused = client.post("/api/household/accept-invite", json={**guest, "token": token, "existing": True})
        assert reused.json()["detail"] == "invite_used"


def test_delete_account_keeps_household_for_others_then_deletes_it(tmp_path):
    owner = {"email": "owner@example.com", "password": "correct horse battery staple"}
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={**owner, "household_name": "The Martins"})
        hid = client.get("/api/auth/me").json()["household_id"]
        token = client.post("/api/household/invites").json()["token"]
        client.post("/api/auth/logout")
        client.post(
            "/api/household/accept-invite",
            json={"token": token, "email": "guest@example.com", "password": "guestguest"},
        )

        wrong = client.post("/api/auth/delete-account", json={"password": "nope"})
        assert wrong.status_code == 400
        assert wrong.json()["detail"] == "wrong_password"

        # The invited member leaves; the household stays for the owner.
        left = client.post("/api/auth/delete-account", json={"password": "guestguest"})
        assert left.status_code == 200
        assert left.json()["household_deleted"] is False
        assert client.get("/api/auth/me").status_code == 401
        assert client.post("/api/auth/login", json={"email": "guest@example.com", "password": "guestguest"}).status_code != 200

        assert client.post("/api/auth/login", json=owner).status_code == 200
        assert client.get("/api/auth/me").json()["household_id"] == hid
        assert len(client.get("/api/household/members").json()["members"]) == 1

        # The last member takes the household with them.
        gone = client.post("/api/auth/delete-account", json={"password": owner["password"]})
        assert gone.status_code == 200
        assert gone.json()["household_deleted"] is True
        assert client.post("/api/auth/login", json=owner).status_code != 200
        client.post("/api/auth/signup", json={**owner, "household_name": "Again"})
        assert client.get("/api/auth/me").status_code == 200


def test_remove_member_who_joined_by_invite(tmp_path):
    with _client(tmp_path) as client:
        client.post(
            "/api/auth/signup",
            json={"email": "owner@example.com", "password": "correct horse battery staple", "household_name": "H"},
        )
        token = client.post("/api/household/invites").json()["token"]
        client.post("/api/auth/logout")
        client.post(
            "/api/household/accept-invite",
            json={"token": token, "email": "guest@example.com", "password": "guestguest"},
        )
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"email": "owner@example.com", "password": "correct horse battery staple"})
        guest = [m for m in client.get("/api/household/members").json()["members"] if m["email"] == "guest@example.com"][0]
        assert client.delete(f"/api/household/members/{guest['id']}").status_code == 200


def test_guest_kitchens_are_private_persist_and_survive_stale_signin(tmp_path):
    from app.deps import GUEST_COOKIE
    with _client(tmp_path) as first, TestClient(create_app()) as second:
        first.cookies.set(SESSION_COOKIE, "expired-signin", domain="testserver.local", path="/")
        assert first.get("/api/auth/status").json()["authenticated"] is False
        assert GUEST_COOKIE in first.cookies
        a = first.get("/api/plans/current").json()
        b = second.get("/api/plans/current").json()
        assert a["id"] != b["id"]
        assert first.get("/api/plans/current").json()["id"] == a["id"]
        assert second.get(f"/api/plans/{a['id']}").status_code == 404
        assert first.put("/api/household", json={"prefs": {"family_portions": 7}}).status_code == 200
        assert second.get("/api/household").json()["prefs"].get("family_portions") != 7
        assert first.get("/api/plans/current").status_code == 200


def test_signup_keeps_guest_data_and_revokes_guest_cookie(tmp_path):
    from app.deps import GUEST_COOKIE
    with _client(tmp_path) as guest:
        plan = guest.get("/api/plans/current").json()
        cookie = guest.cookies.get(GUEST_COOKIE)
        guest.put("/api/household", json={"prefs": {"family_portions": 6}})
        assert guest.post("/api/auth/signup", json={"email": "keep@example.com", "password": "guestguest"}).status_code == 200
        assert guest.get("/api/plans/current").json()["id"] == plan["id"]
        assert guest.get("/api/household").json()["prefs"]["family_portions"] == 6
        with TestClient(create_app(), cookies={GUEST_COOKIE: cookie}) as old_guest:
            assert old_guest.get(f"/api/plans/{plan['id']}").status_code == 404


def test_guest_tastelab_votes_and_filters_persist(tmp_path):
    with _client(tmp_path) as guest, TestClient(create_app()) as other:
        guest.get("/api/auth/status")
        assert guest.post("/api/sessions", json={"anon_id": "test-anon-123", "id": "guest-test", "kind": "snapshot", "body": {"swipes": [{"recipe_id": "395", "liked": True}]}}).status_code == 200
        assert guest.get("/api/taste").json()["votes"] == [{"recipe_id": "395", "liked": True}]
        assert other.get("/api/taste").json()["votes"] == []
        assert guest.put("/api/household", json={"prefs": {"filters": {"diets": ["vegetarian"], "avoids": ["cilantro"]}}}).status_code == 200
        assert "vegetarian" in guest.get("/api/taste").json()["profile"]["diets"]
        assert "cilantro" in guest.get("/api/taste").json()["profile"]["dislikes"]
        guest.post("/api/auth/signup", json={"email": "taste@example.com", "password": "guestguest"})
        assert guest.get("/api/taste").json()["votes"] == [{"recipe_id": "395", "liked": True}]


def test_household_separation_roles_and_account_deletion(tmp_path):
    owner = {"email": "creator@example.com", "password": "correct horse battery staple"}
    guest = {"email": "member@example.com", "password": "memberpassword"}
    with _client(tmp_path) as client:
        client.post('/api/auth/signup', json={**owner, 'household_name': 'Shared'})
        owner_me = client.get('/api/auth/me').json()
        token = client.post('/api/household/invites').json()['token']
        client.post('/api/auth/logout')
        client.post('/api/household/accept-invite', json={**guest, 'token': token})
        member_me = client.get('/api/auth/me').json()
        assert client.post('/api/household/delete', json={'password': guest['password']}).status_code == 400
        assert client.delete(f"/api/household/members/{owner_me['user_id']}").status_code == 400
        assert client.post('/api/household/leave').status_code == 200
        assert client.get('/api/auth/me').json()['household_id'] != owner_me['household_id']
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=owner)
        token = client.post('/api/household/invites').json()['token']
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=guest)
        assert _review_and_join(client, token).status_code == 200
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=owner)
        assert client.post('/api/auth/delete-account', json={'password': owner['password']}).json()['detail'] == 'successor_required'
        assert client.post('/api/household/leave').json()['detail'] == 'successor_required'
        assert client.put(f"/api/household/members/{member_me['user_id']}/role", json={'role': 'admin'}).status_code == 200
        assert client.delete(f"/api/household/members/{member_me['user_id']}").status_code == 200
        client.post('/api/auth/logout')
        assert client.post('/api/auth/login', json=guest).status_code == 200
        assert client.get('/api/auth/me').json()['household_id'] != owner_me['household_id']
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=owner)
        token = client.post('/api/household/invites').json()['token']
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=guest)
        _review_and_join(client, token)
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=owner)
        assert client.put(f"/api/household/members/{member_me['user_id']}/role", json={'role': 'owner'}).status_code == 200
        assert client.post('/api/household/delete', json={'password': 'wrong'}).status_code == 400
        assert client.post('/api/household/delete', json={'password': owner['password']}).status_code == 200
        owner_home = client.get('/api/auth/me').json()['household_id']
        client.post('/api/auth/logout')
        assert client.post('/api/auth/login', json=guest).status_code == 200
        assert client.get('/api/auth/me').json()['household_id'] not in (owner_home, owner_me['household_id'])


def test_deleted_account_retains_only_unlinked_votes(tmp_path):
    import json
    with _client(tmp_path) as client:
        client.post('/api/auth/signup', json={'email': 'history@example.com', 'password': 'historypassword'})
        me = client.get('/api/auth/me').json()
        from app.taste_lab import taste
        taste().init_db()
        with connect() as db:
            pid = db.execute("INSERT INTO taste_people (anon_id, account_id, created_at) VALUES (?, ?, ?) RETURNING id",
                             ('old-browser', str(me['user_id']), 'old-time')).fetchone()['id']
            db.execute("INSERT INTO taste_sessions (id, person_id, created_at, updated_at) VALUES (?, ?, ?, ?)", ('old-session', pid, 'old-time', 'old-time'))
            db.execute("INSERT INTO taste_events (session_id, t, kind, body) VALUES (?, ?, 'snapshot', ?)",
                       ('old-session', 'old-time', json.dumps({'id': 'old-session', 'email': 'history@example.com', 'swipes': [{'recipe_id': '42', 'liked': True, 'name': 'secret'}]})))
            db.commit()
        assert client.post('/api/auth/delete-account', json={'password': 'historypassword'}).status_code == 200
        with connect() as db:
            row = db.execute('SELECT * FROM anonymous_taste_history').fetchone()
            assert json.loads(row['votes_json']) == {'42': 'like'}
            assert row['scope'] == 'individual'
            assert not db.execute('SELECT id FROM taste_people').fetchone()
            assert not db.execute('SELECT id FROM taste_events').fetchone()


def test_creator_can_delete_account_after_choosing_successor(tmp_path):
    with _client(tmp_path) as client:
        owner = {'email': 'owner-transfer@example.com', 'password': 'ownerpassword'}
        guest = {'email': 'successor@example.com', 'password': 'memberpassword'}
        client.post('/api/auth/signup', json=owner)
        home = client.get('/api/auth/me').json()['household_id']
        token = client.post('/api/household/invites').json()['token']
        client.post('/api/auth/logout')
        client.post('/api/household/accept-invite', json={**guest, 'token': token})
        successor_id = client.get('/api/auth/me').json()['user_id']
        client.post('/api/auth/logout')
        client.post('/api/auth/login', json=owner)
        assert client.put(f'/api/household/members/{successor_id}/role', json={'role': 'owner'}).status_code == 200
        assert client.post('/api/auth/delete-account', json={'password': owner['password']}).json()['household_deleted'] is False
        assert client.post('/api/auth/login', json=guest).status_code == 200
        assert client.get('/api/auth/me').json()['household_id'] == home
        assert client.get('/api/household/members').json()['members'][0]['household_role'] == 'owner'


def test_forgot_password_says_when_email_is_down(tmp_path, monkeypatch):
    for key in ("RESEND_API_KEY", "MAIL_FROM", "PUBLIC_URL"):
        monkeypatch.delenv(key, raising=False)
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "you@example.com", "password": "correct horse battery staple",
                                              "household_name": "Our house"})
        # Same answer with or without an account, so it doesn't reveal who has one.
        for email in ("you@example.com", "nobody@example.com"):
            res = client.post("/api/auth/forgot-password", json={"email": email})
            assert res.status_code == 503
            assert res.json()["detail"] == "mail_unavailable"
            assert "can't send email" in res.json()["message"]


def test_forgot_password_reports_a_failed_send(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("MAIL_FROM", "Dinnerdesk <hello@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")

    def broken(*_args):
        raise RuntimeError("Resend said no")

    monkeypatch.setattr("app.auth_routes.send_reset_email", broken)
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "you@example.com", "password": "correct horse battery staple",
                                              "household_name": "Our house"})
        # Unverified: same answer as an unknown address, and nothing is sent.
        assert client.post("/api/auth/forgot-password", json={"email": "you@example.com"}).status_code == 200
        with connect() as db:
            db.execute(
                "UPDATE users SET email_verified_at = ? WHERE email = ?",
                ("2020-01-01T00:00:00+00:00", "you@example.com"),
            )
            db.commit()
        assert client.post("/api/auth/forgot-password", json={"email": "you@example.com"}).status_code == 503
        assert client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"}).status_code == 200


def test_username_account_signs_up_and_logs_in_without_email(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("MAIL_FROM", "Dinnerdesk <hello@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")
    with _client(tmp_path) as client:
        res = client.post("/api/auth/signup", json={
            "email": " Kitchen.Fan ", "password": "correct horse battery staple", "household_name": "Ours"})
        assert res.status_code == 200
        me = client.get("/api/auth/me").json()
        assert me["email"] == "kitchen.fan"
        assert me["has_email"] is False
        client.post("/api/auth/logout")
        ok = client.post("/api/auth/login", json={"email": "KITCHEN.FAN", "password": "correct horse battery staple"})
        assert ok.status_code == 200
        # Without a recovery email, a username account can't invite people into its household.
        invite = client.post("/api/household/invites")
        assert invite.status_code == 400
        assert invite.json()["detail"] == "email_required_to_invite"

        taken = client.post("/api/auth/signup", json={
            "email": "kitchen.fan", "password": "correct horse battery staple", "household_name": "x"})
        assert taken.json()["detail"] == "email_taken"
        for bad in ("ab", "has space", "x" * 31):
            res = client.post("/api/auth/signup", json={
                "email": bad, "password": "correct horse battery staple", "household_name": "x"})
            assert res.json()["detail"] == "invalid_username", bad

        # No email means no reset, but the answer matches every other name so nobody can probe
        # which usernames have a recovery email.
        for name in ("kitchen.fan", "nobody.here"):
            assert client.post("/api/auth/forgot-password", json={"email": name}).json() == {"ok": True}


def test_signup_rejects_an_address_that_is_not_an_email(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("MAIL_FROM", "Dinnerdesk <hello@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")
    monkeypatch.setattr("app.auth_routes.send_verify_email", lambda *_: None)
    password = "correct horse battery staple"
    with _client(tmp_path) as client:
        for bad in (
            "not-an-email@", "@example.com", "a@b", "user@", "user @example.com",
            "user@@example.com", ".user@example.com", "user.@example.com",
            "user..name@example.com", "user@-example.com", "user@.com",
        ):
            res = client.post("/api/auth/signup", json={"email": bad, "password": password, "household_name": "x"})
            assert res.status_code == 400, bad
            assert res.json()["detail"] == "invalid_email", bad
            assert res.json()["message"] == "Enter a valid email address."

        ok = client.post("/api/auth/signup", json={
            "email": " First.Last+Tag@Example.co.uk ", "password": password, "household_name": "Ours"})
        assert ok.status_code == 200
        assert client.get("/api/auth/me").json()["email"] == "first.last+tag@example.co.uk"
        client.post("/api/auth/logout")
        for address in ("_cook@example.com", "cook_@example.com"):
            client.post("/api/auth/logout")
            made = client.post("/api/auth/signup", json={"email": address, "password": password, "household_name": "Ours"})
            assert made.status_code == 200, address
            assert client.get("/api/auth/me").json()["email"] == address
        res = client.post("/api/auth/verify-email", json={"email": "a@b", "password": password})
        assert res.json()["detail"] == "invalid_email"
        assert res.json()["message"] == "Enter a valid email address."


def test_unverified_signup_can_confirm_change_and_remove_email(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("MAIL_FROM", "Dinnerdesk <hello@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")
    sent = []
    monkeypatch.setattr("app.auth_routes.send_verify_email", lambda to, link: sent.append((to, link)))
    password = "correct horse battery staple"
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "you@exmaple.com", "password": password, "household_name": "Ours"})
        me = client.get("/api/auth/me").json()
        assert me["email_verified"] is False

        # A new address needs the password, and nothing changes until its link is opened.
        assert client.post("/api/auth/verify-email", json={"email": "you@example.com"}).json()["detail"] == "wrong_password"
        assert client.post("/api/auth/verify-email", json={"email": "you@example.com", "password": password}).status_code == 200
        assert sent[-1][0] == "you@example.com"
        assert client.get("/api/auth/me").json()["email"] == "you@exmaple.com"

        token = sent[-1][1].rsplit("/", 1)[1]
        assert client.post("/api/auth/confirm-email", json={"token": token}).json()["email"] == "you@example.com"
        me = client.get("/api/auth/me").json()
        assert me["email"] == "you@example.com" and me["email_verified"] is True
        assert client.post("/api/auth/confirm-email", json={"token": token}).json()["detail"] == "verify_invalid"
        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"email": "you@example.com", "password": password}).status_code == 200

        # Re-sending to the current address needs no password.
        assert client.post("/api/auth/verify-email", json={}).json()["email"] == "you@example.com"

        # Removing the email: sign in with a username instead. Open links stop working.
        open_token = sent[-1][1].rsplit("/", 1)[1]
        assert client.post("/api/auth/use-username", json={"username": "cook", "password": "nope"}).json()["detail"] == "wrong_password"
        assert client.post("/api/auth/use-username", json={"username": "cook", "password": password}).status_code == 200
        me = client.get("/api/auth/me").json()
        assert me["email"] == "cook" and me["has_email"] is False and me["email_verified"] is False
        assert client.post("/api/auth/confirm-email", json={"token": open_token}).json()["detail"] == "verify_invalid"


def test_confirm_email_refuses_an_address_taken_meanwhile(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("MAIL_FROM", "Dinnerdesk <hello@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")
    sent = []
    monkeypatch.setattr("app.auth_routes.send_verify_email", lambda to, link: sent.append(link))
    password = "correct horse battery staple"
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "a@example.com", "password": password, "household_name": "A"})
        client.post("/api/auth/verify-email", json={"email": "b@example.com", "password": password})
        client.post("/api/auth/logout")
        client.post("/api/auth/signup", json={"email": "b@example.com", "password": password, "household_name": "B"})
        res = client.post("/api/auth/confirm-email", json={"token": sent[-1].rsplit("/", 1)[1]})
        assert res.json()["detail"] == "email_taken"


def test_username_account_adds_a_recovery_email(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("MAIL_FROM", "Dinnerdesk <hello@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")
    sent, links = [], []
    monkeypatch.setattr("app.auth_routes.send_reset_email", lambda to, link: sent.append(to) or True)
    monkeypatch.setattr("app.auth_routes.send_verify_email", lambda to, link: links.append(link.rsplit("/", 1)[1]))
    password = "correct horse battery staple"
    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "other@example.com", "password": password, "household_name": "x"})
        client.post("/api/auth/logout")
        client.post("/api/auth/signup", json={"email": "kitchen.fan", "password": password, "household_name": "Ours"})
        add = lambda email, pw=password: client.post("/api/auth/verify-email", json={"email": email, "password": pw})
        assert add("fan@example.com", "nope").json()["detail"] == "wrong_password"
        assert add("nope").json()["detail"] == "invalid_email"
        assert add("other@example.com").json()["detail"] == "email_taken"

        # A typo changes nothing; only the opened link sets the recovery email.
        assert add("fan@exmaple.com").status_code == 200
        assert add(" Fan@Example.com ").status_code == 200
        assert client.get("/api/auth/me").json()["recovery_email"] is None
        assert client.post("/api/auth/confirm-email", json={"token": links[-1]}).status_code == 200
        me = client.get("/api/auth/me").json()
        assert me["email"] == "kitchen.fan" and me["recovery_email"] == "fan@example.com" and me["email_verified"]
        assert client.post("/api/auth/confirm-email", json={"token": links[0]}).json()["detail"] == "verify_invalid"
        assert client.post("/api/household/invites").status_code == 200

        # Either name signs in; resets go to the recovery email.
        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"email": "fan@example.com", "password": password}).status_code == 200
        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"email": "kitchen.fan", "password": password}).status_code == 200
        assert client.post("/api/auth/forgot-password", json={"email": "kitchen.fan"}).status_code == 200
        assert client.post("/api/auth/forgot-password", json={"email": "fan@example.com"}).status_code == 200
        assert sent == ["fan@example.com", "fan@example.com"]

        # Nobody else can take it as a login, recovery email, or by changing their own email.
        client.post("/api/auth/logout")
        taken = client.post("/api/auth/signup", json={"email": "fan@example.com", "password": password, "household_name": "x"})
        assert taken.json()["detail"] == "email_taken"
        assert client.post("/api/auth/login", json={"email": "other@example.com", "password": password}).status_code == 200
        assert add("fan@example.com").json()["detail"] == "email_taken"
        assert client.post("/api/auth/use-username", json={"username": "kitchen.fan", "password": password}).json()["detail"] == "email_taken"

        # Removing it needs the password; then there's no reset address again.
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"email": "kitchen.fan", "password": password})
        assert client.post("/api/auth/remove-recovery-email", json={"password": "nope"}).json()["detail"] == "wrong_password"
        assert client.post("/api/auth/remove-recovery-email", json={"password": password}).status_code == 200
        me = client.get("/api/auth/me").json()
        assert me["recovery_email"] is None and me["email_verified"] is False
        assert client.post("/api/auth/forgot-password", json={"email": "kitchen.fan"}).json() == {"ok": True}
        assert sent == ["fan@example.com", "fan@example.com"]


def test_tastelab_saves_only_to_own_history(tmp_path):
    vote = lambda rid: {"id": "shared-session", "anon_id": "guest-1", "kind": "snapshot",
                        "body": {"swipes": [{"recipe_id": rid, "liked": True}]}}
    with _client(tmp_path) as victim, TestClient(create_app()) as attacker:
        victim.get("/api/auth/status")
        attacker.get("/api/auth/status")
        assert victim.post("/api/sessions", json=vote("1")).status_code == 200
        assert attacker.post("/api/sessions", json=vote("2")).status_code == 200
        assert victim.get("/api/taste").json()["votes"] == [{"recipe_id": "1", "liked": True}]
        assert attacker.get("/api/taste").json()["votes"] == [{"recipe_id": "2", "liked": True}]


def _signup(client, email, password="userpassword"):
    client.post("/api/auth/signup", json={"email": email, "password": password})
    return client.get("/api/auth/me").json()["user_id"]


def test_admin_users_page_and_actions_are_admin_only(tmp_path):
    with _client(tmp_path) as user:
        uid = _signup(user, "plain@example.com")
        assert user.get("/admin/users").status_code == 403
        assert user.post(f"/admin/users/{uid}/unlock", json={}).status_code == 403


def test_admin_manages_sign_in(tmp_path):
    import json
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "cook@example.com")
        page = admin.get("/admin/users").text
        assert "cook@example.com" in page and "/*DATA*/null" not in page
        token = user.cookies.get(SESSION_COOKIE)
        assert token not in page

        # Lockout, then clear it.
        user.post("/api/auth/logout")
        for _ in range(5):
            user.post("/api/auth/login", json={"email": "cook@example.com", "password": "wrongwrong"})
        assert user.post("/api/auth/login", json={"email": "cook@example.com", "password": "userpassword"}).status_code == 423
        assert admin.post(f"/admin/users/{uid}/unlock", json={}).status_code == 200
        assert user.post("/api/auth/login", json={"email": "cook@example.com", "password": "userpassword"}).status_code == 200

        # Sessions: one, then everywhere.
        data = json.loads(admin.get("/admin/users").text.split("const DATA = ")[1].split(";\n")[0])
        sessions = next(u for u in data["users"] if u["id"] == uid)["sessions"]
        assert len(sessions) == 1
        assert admin.post(f"/admin/users/{uid}/end-sessions", json={"session": sessions[0]["id"]}).status_code == 200
        assert user.get("/api/auth/me").status_code == 401

        # Password set by the admin works; too short is refused with a message.
        bad = admin.post(f"/admin/users/{uid}/password", json={"password": "short"})
        assert bad.status_code == 400 and bad.json()["message"]
        assert admin.post(f"/admin/users/{uid}/password", json={"password": "brandnewpass"}).status_code == 200
        assert user.post("/api/auth/login", json={"email": "cook@example.com", "password": "brandnewpass"}).status_code == 200

        # Login name: to a username, recovery email, then back to an email.
        assert admin.post(f"/admin/users/{uid}/login", json={"login": "admin@example.test"}).json()["detail"] == "email_taken"
        assert admin.post(f"/admin/users/{uid}/login", json={"login": "not-an-email@"}).json()["detail"] == "invalid_email"
        assert admin.post(f"/admin/users/{uid}/login", json={"login": "cookname"}).status_code == 200
        assert admin.post(f"/admin/users/{uid}/recovery-email", json={"email": "a@b"}).json()["detail"] == "invalid_email"
        assert admin.post(f"/admin/users/{uid}/recovery-email", json={"email": "not an email"}).json()["detail"] == "invalid_email"
        assert admin.post(f"/admin/users/{uid}/recovery-email", json={"email": "back@example.com"}).status_code == 200
        with connect() as db:
            row = db.execute("SELECT email, recovery_email FROM users WHERE id = ?", (uid,)).fetchone()
            assert (row["email"], row["recovery_email"]) == ("cookname", "back@example.com")
        assert admin.post(f"/admin/users/{uid}/login", json={"login": "new@example.com"}).status_code == 200
        assert admin.post(f"/admin/users/{uid}/recovery-email", json={"email": "x@example.com"}).status_code == 400
        assert user.post("/api/auth/login", json={"email": "new@example.com", "password": "brandnewpass"}).status_code == 200
        assert admin.post(f"/admin/users/{uid}/nope", json={}).status_code == 404


def test_admin_moves_users_between_households_and_sets_roles(tmp_path):
    with _client(tmp_path) as admin, TestClient(create_app()) as a, TestClient(create_app()) as b:
        _signup(admin, "admin@example.test")
        ua, ub = _signup(a, "a@example.com"), _signup(b, "b@example.com")
        with connect() as db:
            ha, hb = (db.execute("SELECT household_id FROM users WHERE id = ?", (u,)).fetchone()["household_id"] for u in (ua, ub))
        assert admin.post(f"/admin/users/{ub}/household", json={"household_id": ha}).status_code == 200
        with connect() as db:
            assert db.execute("SELECT household_role FROM users WHERE id = ?", (ub,)).fetchone()["household_role"] == "member"
            assert not db.execute("SELECT 1 FROM households WHERE id = ?", (hb,)).fetchone()
        assert b.get("/api/auth/me").json()["household_id"] == ha
        # The owner can't step down or leave while others are home; making b owner frees them.
        assert admin.post(f"/admin/users/{ua}/role", json={"role": "member"}).json()["detail"] == "successor_required"
        assert admin.post(f"/admin/users/{ua}/household", json={"household_id": None}).json()["detail"] == "successor_required"
        assert admin.post(f"/admin/users/{ub}/role", json={"role": "owner"}).status_code == 200
        assert admin.post(f"/admin/users/{ua}/household", json={"household_id": None}).status_code == 200
        with connect() as db:
            roles = {r["id"]: (r["household_id"], r["household_role"]) for r in db.execute("SELECT * FROM users WHERE id IN (?, ?)", (ua, ub))}
        assert roles[ub] == (ha, "owner") and roles[ua][0] != ha and roles[ua][1] == "owner"
        assert admin.post(f"/admin/users/{ua}/household", json={"household_id": 999999}).json()["detail"] == "not_found"


def test_admin_resets_taste_lab(tmp_path):
    import json
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "taster@example.com")
        from app.taste_lab import taste
        taste().init_db()
        with connect() as db:
            pid = db.execute("INSERT INTO taste_people (anon_id, account_id, created_at) VALUES (?, ?, ?) RETURNING id",
                             ("browser", str(uid), "t")).fetchone()["id"]
            db.execute("INSERT INTO taste_sessions (id, person_id, created_at, updated_at) VALUES (?, ?, ?, ?)", ("s1", pid, "t", "t"))
            db.execute("INSERT INTO taste_events (session_id, t, kind, body) VALUES (?, ?, 'snapshot', ?)",
                       ("s1", "t", json.dumps({"swipes": [{"recipe_id": "7", "liked": False}]})))
            db.execute("INSERT INTO taste_sessions (id, person_id, created_at, updated_at) VALUES (?, ?, ?, ?)", ("s2", pid, "t", "t"))
            db.execute("INSERT INTO taste_events (session_id, t, kind, body) VALUES (?, ?, 'snapshot', ?)",
                       ("s2", "t", json.dumps({"swipes": [{"recipe_id": "7", "liked": True},
                                                         {"recipe_id": "8", "liked": False}]})))
            db.commit()
        page = admin.get("/admin/users").text
        assert '"taste_sessions": 2, "taste_likes": 1, "taste_dislikes": 1' in page
        url = f"/admin/users/{uid}/taste"
        assert user.get(url).status_code == 403
        assert admin.get(url).json()["ratings"] == [
            {"recipe_id": "7", "name": None, "liked": True},
            {"recipe_id": "8", "name": None, "liked": False},
        ]
        assert user.post(f"/admin/users/{uid}/reset-taste", json={}).status_code == 403
        assert admin.post(f"/admin/users/{uid}/reset-taste", json={}).status_code == 200
        assert admin.get(url).json() == {"ratings": []}
        assert '"taste_sessions": 0, "taste_likes": 0, "taste_dislikes": 0' in admin.get("/admin/users").text
        with connect() as db:
            assert not db.execute("SELECT 1 FROM taste_people WHERE account_id = ?", (str(uid),)).fetchone()
            assert json.loads(db.execute("SELECT votes_json FROM anonymous_taste_history").fetchone()["votes_json"]) == {"7": "like", "8": "pass"}


def test_admin_emails_reset_and_confirm_links(tmp_path, monkeypatch):
    for key, value in (("RESEND_API_KEY", "k"), ("MAIL_FROM", "x <x@example.com>"), ("PUBLIC_URL", "https://example.com")):
        monkeypatch.setenv(key, value)
    sent = []
    monkeypatch.setattr("app.admin_routes.send_reset_email", lambda to, link: sent.append(("reset", to, link)))
    monkeypatch.setattr("app.admin_routes.send_verify_email", lambda to, link: sent.append(("verify", to, link)))
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "mailme@example.com")
        refused = admin.post(f"/admin/users/{uid}/send-reset", json={})
        assert refused.status_code == 400 and refused.json()["detail"] == "email_unverified"
        with connect() as db:
            db.execute(
                "UPDATE users SET email_verified_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+00:00", uid),
            )
            db.commit()
        assert admin.post(f"/admin/users/{uid}/send-reset", json={}).status_code == 200
        assert admin.post(f"/admin/users/{uid}/resend-confirmation", json={}).status_code == 200
        assert [(kind, to) for kind, to, _ in sent] == [("reset", "mailme@example.com"), ("verify", "mailme@example.com")]
        assert sent[0][2].startswith("https://example.com/reset/") and sent[1][2].startswith("https://example.com/verify/")
        for _ in range(2):
            admin.post(f"/admin/users/{uid}/send-reset", json={})
        too_many = admin.post(f"/admin/users/{uid}/send-reset", json={})
        assert too_many.status_code == 400 and too_many.json()["detail"] == "too_many"
        monkeypatch.delenv("RESEND_API_KEY")
        assert admin.post(f"/admin/users/{uid}/resend-confirmation", json={}).status_code == 503


def test_users_page_shows_last_seen_and_device(tmp_path):
    import json
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "seen@example.com")
        user.post("/api/auth/logout")
        user.post("/api/auth/login", json={"email": "seen@example.com", "password": "userpassword"},
                  headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15"})
        user.get("/api/auth/status")
        data = json.loads(admin.get("/admin/users").text.split("const DATA = ")[1].split(";\n")[0])
        row = next(u for u in data["users"] if u["id"] == uid)
        assert row["last_seen"] and [s["device"] for s in row["sessions"]] == ["Safari on Mac"]


def test_describe_device():
    from app.auth import describe_device
    assert describe_device("", "ios 1.2 (34)") == "iOS app 1.2 (34)"
    assert describe_device("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) CriOS/130.0 Mobile Safari/604.1") == "Chrome on iPhone"
    assert describe_device("Mozilla/5.0 (Windows NT 10.0) Chrome/130.0 Safari/537.36 Edg/130.0") == "Edge on Windows"


def test_users_page_leaves_out_expired_sessions(tmp_path):
    import json
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "stale@example.com")
        with connect() as db:
            db.execute("UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00' WHERE user_id = ?", (uid,))
            db.commit()
        data = json.loads(admin.get("/admin/users").text.split("const DATA = ")[1].split(";\n")[0])
        assert next(u for u in data["users"] if u["id"] == uid)["sessions"] == []


def _page_data(client, path):
    import json
    return json.loads(client.get(path).text.split("const DATA = ")[1].split(";\n")[0])


def test_super_admin_promotes_admins_and_every_change_is_logged(tmp_path):
    with _client(tmp_path) as boss, TestClient(create_app()) as helper, TestClient(create_app()) as cook:
        _signup(boss, "admin@example.test")
        hid, cid = _signup(helper, "helper@example.com"), _signup(cook, "cook@example.com")
        assert helper.get("/admin/users").status_code == 403
        assert boss.post(f"/admin/users/{hid}/site-admin", json={"admin": True}).status_code == 200
        assert helper.get("/admin/users").status_code == 200 and helper.get("/api/auth/me").json()["admin"] is True

        # A promoted admin can manage cooks, but not admins or who is one.
        assert helper.post(f"/admin/users/{cid}/unlock", json={}).status_code == 200
        boss_id = boss.get("/api/auth/me").json()["user_id"]
        assert helper.post(f"/admin/users/{boss_id}/unlock", json={}).status_code == 403
        assert helper.post(f"/admin/users/{cid}/site-admin", json={"admin": True}).status_code == 403
        assert boss.post(f"/admin/users/{boss_id}/site-admin", json={"admin": False}).json()["detail"] == "super_admin"

        log = _page_data(boss, "/admin/users")["log"]
        assert [(e["admin_label"], e["target_label"], e["detail"]) for e in log] == [
            ("helper@example.com", "cook@example.com", "cleared the lockout"),
            ("admin@example.test", "helper@example.com", "made them an admin"),
        ]
        assert boss.post(f"/admin/users/{hid}/site-admin", json={"admin": False}).status_code == 200
        assert helper.get("/admin/users").status_code == 403

        # A deleted account's address doesn't stay in the log.
        assert cook.post("/api/auth/delete-account", json={"password": "userpassword"}).status_code == 200
        labels = {e["target_label"] for e in _page_data(boss, "/admin/users")["log"]}
        assert "cook@example.com" not in labels and "deleted account" in labels


def test_inbox_shows_who_sent_it_their_device_settings_and_trail(tmp_path):
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "reporter@example.com")
        user.put("/api/household", json={"prefs": {"filters": {"diets": ["vegetarian"]}, "family_portions": 4}})
        sent = user.post("/api/feedback", json={"kind": "bug", "note": "Broke", "pages": ["10:00:00 /grocery"],
                                                "errors": ["10:00:01 GET /api/plans 500: boom"]},
                         headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile Safari/604.1"})
        assert sent.status_code == 200
        with connect() as db:
            recipe = db.execute("INSERT INTO recipes (name, created_at, updated_at) VALUES ('Soup', 'now', 'now') RETURNING id").fetchone()["id"]
            db.commit()
        assert user.post(f"/api/recipes/{recipe}/report", json={"reason": "steps", "note": "x"}).status_code == 200
        items = {i["kind"]: i for i in _page_data(admin, "/admin/inbox")["items"]}
        bug, report = items["bug"], items["recipe"]
        assert (bug["email"], bug["user_id"], bug["device"]) == ("reporter@example.com", uid, "Safari on iPhone")
        assert bug["pages"] == ["10:00:00 /grocery"] and bug["errors"] == ["10:00:01 GET /api/plans 500: boom"]
        assert bug["settings"]["diets"] == ["vegetarian"] and bug["settings"]["family_portions"] == 4
        assert (report["email"], report["user_id"]) == ("reporter@example.com", uid)
        assert [a["login"] for a in report["household_accounts"]] == ["reporter@example.com"]


def test_promoted_admin_cannot_demote_an_admin_by_making_someone_else_owner(tmp_path):
    with _client(tmp_path) as boss, TestClient(create_app()) as helper, TestClient(create_app()) as partner:
        _signup(boss, "admin@example.test")
        hid = _signup(helper, "helper@example.com")
        boss.post(f"/admin/users/{hid}/site-admin", json={"admin": True})
        invite = boss.post("/api/household/invites").json()
        token = invite.get("token") or invite["url"].rsplit("/", 1)[-1]
        partner.post("/api/household/accept-invite", json={"token": token, "email": "partner@example.com", "password": "userpassword"})
        pid = partner.get("/api/auth/me").json()["user_id"]
        # The boss owns that household; making the partner owner would demote the boss.
        assert helper.post(f"/admin/users/{pid}/role", json={"role": "owner"}).status_code == 403
        assert helper.post(f"/admin/users/{pid}/role", json={"role": "admin"}).status_code == 200


def test_deleted_account_addresses_leave_the_admin_log(tmp_path):
    with _client(tmp_path) as admin, TestClient(create_app()) as user:
        _signup(admin, "admin@example.test")
        uid = _signup(user, "gone@example.com")
        admin.post(f"/admin/users/{uid}/login", json={"login": "renamed@example.com"})
        user.post("/api/auth/login", json={"email": "renamed@example.com", "password": "userpassword"})
        assert user.post("/api/auth/delete-account", json={"password": "userpassword"}).status_code == 200
        page = admin.get("/admin/users").text
        assert "renamed@example.com" not in page and "gone@example.com" not in page


# Privacy agreements (app/privacy.py): a guest kitchen agrees once from the first-open screen; an
# account agrees with the signup checkbox; a new version asks again.

def test_guest_agrees_once_per_kitchen(tmp_path):
    with _client(tmp_path) as guest, TestClient(create_app()) as other:
        status = guest.get("/api/auth/status").json()
        assert status["privacy_agreed"] is False
        assert status["privacy_version"]
        body = {"privacy_version": status["privacy_version"]}
        assert guest.post("/api/privacy/agree", json=body).status_code == 200
        assert guest.post("/api/privacy/agree", json=body).status_code == 200  # a second tap is harmless
        assert guest.get("/api/auth/status").json()["privacy_agreed"] is True
        # Another guest kitchen hasn't agreed.
        assert other.get("/api/auth/status").json()["privacy_agreed"] is False


def test_signup_checkbox_records_agreement(tmp_path):
    with _client(tmp_path) as client:
        refused = client.post("/api/auth/signup", json={
            "email": "no@example.com", "password": "guestguest", "agreed_privacy": False})
        assert refused.status_code == 400
        assert refused.json()["detail"] == "privacy_not_agreed"
        version = client.get("/api/auth/status").json()["privacy_version"]
        assert client.post("/api/auth/signup", json={
            "email": "yes@example.com", "password": "guestguest",
            "agreed_privacy": True, "privacy_version": version}).status_code == 200
        assert client.get("/api/auth/status").json()["privacy_agreed"] is True


def test_ios_privacy_version_matches_server():
    from app import privacy

    root = Path(__file__).resolve().parents[1]
    auth_api = root / "ios/dinnerdesk/AuthAPI.swift"
    copy = root / "ios/dinnerdesk/copy.json"
    assert f'privacyVersion = "{privacy.PRIVACY_VERSION}"' in auth_api.read_text(encoding="utf-8")
    assert f'"privacy.version": "{privacy.PRIVACY_VERSION}"' in copy.read_text(encoding="utf-8")


@pytest.mark.parametrize("consent", [{}, {"agreed_privacy": True},
                                     {"agreed_privacy": True, "privacy_version": "2026-11-23"}])
def test_older_app_signup_is_asked_on_next_open(tmp_path, consent):
    with _client(tmp_path) as client:
        assert client.post("/api/auth/signup", json={
            "email": "old@example.com", "password": "guestguest", **consent}).status_code == 200
        status = client.get("/api/auth/status").json()
        assert status["privacy_agreed"] is False
        # The store build posts no version. That still records the agreement.
        assert client.post("/api/privacy/agree", headers={"content-type": "application/json"}).status_code == 200
        assert client.get("/api/auth/status").json()["privacy_agreed"] is True


def test_guest_agreement_does_not_stand_in_for_the_account(tmp_path):
    with _client(tmp_path) as client:
        version = client.get("/api/auth/status").json()["privacy_version"]
        assert client.post("/api/privacy/agree", json={"privacy_version": version}).status_code == 200
        client.post("/api/auth/signup", json={"email": "acct@example.com", "password": "guestguest"})
        assert client.get("/api/auth/status").json()["privacy_agreed"] is False


def test_new_privacy_version_asks_again(tmp_path, monkeypatch):
    from app import privacy
    with _client(tmp_path) as client:
        body = {"privacy_version": privacy.PRIVACY_VERSION}
        assert client.post("/api/privacy/agree", json=body).status_code == 200
        monkeypatch.setattr(privacy, "PRIVACY_VERSION", "2099-01-01")
        assert client.get("/api/auth/status").json()["privacy_agreed"] is False
        # An older build can still agree. The tap is recorded as the version now current.
        assert client.post("/api/privacy/agree", json=body).status_code == 200
        assert client.get("/api/auth/status").json()["privacy_agreed"] is True


def test_privacy_agreements_deduplicate_legacy_and_new_records(monkeypatch):
    from app import privacy

    db = connect()
    try:
        init_db(db)
        accounts = []
        for n in (1, 2):
            household_id = db.execute("INSERT INTO households (name, created_at) VALUES ('Kitchen', '')").lastrowid
            user_id = db.execute(
                "INSERT INTO users (household_id, email, password_hash, created_at) VALUES (?, ?, '', '')",
                (household_id, f"consent{n}@example.com"),
            ).lastrowid
            accounts.append((household_id, user_id))

        db.execute("DROP INDEX privacy_agreements_account_version")
        db.execute("DROP INDEX privacy_agreements_guest_version")
        owners = accounts + [(household_id, None) for household_id, _ in accounts]
        for index, (household_id, user_id) in enumerate(owners):
            privacy.record(db, household_id, user_id)
            # Accounts keep their consent when changing households.
            privacy.record(db, accounts[1][0] if index == 0 else household_id, user_id)
        legacy_ids = [row["id"] for row in db.execute("SELECT id FROM privacy_agreements ORDER BY id").fetchall()]
        assert len(legacy_ids) == 8
        first_ids = legacy_ids[::2]
        init_db(db)
        assert [row["id"] for row in db.execute("SELECT id FROM privacy_agreements ORDER BY id").fetchall()] == first_ids

        for owner in owners:
            privacy.record(db, *owner)
        assert [row["id"] for row in db.execute("SELECT id FROM privacy_agreements ORDER BY id").fetchall()] == first_ids

        monkeypatch.setattr(privacy, "PRIVACY_VERSION", "2099-01-01")
        for owner in owners:
            privacy.record(db, *owner)
            privacy.record(db, *owner)
        rows = db.execute(
            "SELECT household_id, user_id FROM privacy_agreements WHERE policy_version = ? ORDER BY id",
            (privacy.PRIVACY_VERSION,),
        ).fetchall()
        assert [(row["household_id"], row["user_id"]) for row in rows] == owners
        assert db.execute("SELECT COUNT(*) AS count FROM privacy_agreements").fetchone()["count"] == 8
    finally:
        db.close()

def _review_and_join(client, token):
    review = client.post("/api/household/join/review", json={"token": token}).json()
    return client.post("/api/household/join", json={"token": token, "revision": review["revision"]})


@pytest.mark.parametrize("keep", [False, True])
def test_solo_join_review_and_transfer(tmp_path, monkeypatch, keep):
    import json
    from app.domain.diet_filter import allowed, blocks_for
    from app.taste_lab import taste, snapshots_for_accounts, public_taste

    with _client(tmp_path) as client:
        client.post("/api/auth/signup", json={"email": "host@example.org", "password": "host-password"})
        home = client.get("/api/auth/me").json()["household_id"]
        token = client.post("/api/household/invites").json()["token"]
        client.post("/api/auth/logout")
        client.post("/api/auth/signup", json={"email": "sam@example.org", "password": "join-password"})
        me = client.get("/api/auth/me").json()
        old, uid = me["household_id"], str(me["user_id"])
        taste().init_db()
        with connect() as db:
            def recipe(name, owner=None):
                return db.execute("""INSERT INTO recipes (name, household_id, created_at, updated_at)
                    VALUES (?, ?, 't', 't') RETURNING id""", (name, owner)).fetchone()["id"]

            rid, own = recipe("Stew"), recipe("Cake", old)
            for hid, diet, allergy, account, liked in [
                (home, "omnivore", "egg", f"guest:{home}", False),
                (old, "vegetarian", "peanut", f"guest:{old}", True),
            ]:
                prefs = {"filters": {"diets": [diet], "allergens": [allergy], "avoids": [f"avoid{hid}"]}}
                db.execute("UPDATE households SET prefs_json = ? WHERE id = ?", (json.dumps(prefs), hid))
                db.execute("""INSERT INTO household_recipe_edits (household_id,recipe_id,name,updated_at)
                    VALUES (?,?,?,'t')""", (hid, rid, diet))
                pid = taste().account_person(db, account)
                db.execute("INSERT INTO taste_sessions VALUES (?, ?, 't', 't')", (account, pid))
                db.execute("""INSERT INTO taste_events (session_id,t,kind,body) VALUES (?,'t','snapshot',?)""",
                           (account, json.dumps({"swipes": [{"recipe_id": rid, "liked": liked}]})))
            db.execute("INSERT INTO household_hidden_recipes VALUES (?, ?, 't')", (home, rid))
            db.execute("INSERT INTO household_favorites VALUES (?, ?, 't')", (old, rid))
            db.execute("INSERT INTO household_try_later VALUES (?, ?, 't')", (old, rid))
            db.execute("INSERT INTO household_meal_ratings VALUES (?, ?, 1, 't')", (old, own))
            db.execute("INSERT INTO pantry_items (household_id,name,never_shop) VALUES (?, 'Salt', 1)", (old,))
            plan = db.execute("""INSERT INTO plans (household_id,start_date,created_at,status)
                VALUES (?, '2026-12-01','t','active') RETURNING id""", (old,)).fetchone()["id"]

        path = "/api/household/join"
        assert client.post(path, json={"token": token}).status_code == 400
        review = client.post(path + "/review", json={"token": token}).json()
        assert review["suggested"] == "vegetarian" and review["different"]
        assert "peanut" in review["summary"] and "omnivore" in review["summary"]
        assert review["hidden"] == [{"id": rid, "name": "Stew"}]
        assert review["passed"] == ["Stew"]
        body = {"token": token, "revision": review["revision"], "restore": [] if keep else [rid], "keep": keep}
        # Fail after transfer, session reassignment and invite consumption, then retry.
        def fail_cleanup(*args):
            raise RuntimeError("cleanup failed")

        with monkeypatch.context() as patch:
            patch.setattr("app.auth._delete_household", fail_cleanup)
            with pytest.raises(RuntimeError, match="cleanup failed"):
                client.post(path, json=body)
        with connect() as db:
            assert db.execute("SELECT household_id FROM recipes WHERE id = ?", (own,)).fetchone()[0] == old
            assert db.execute("SELECT used_at FROM household_invites WHERE token = ?", (token,)).fetchone()[0] is None
        assert client.post(path, json={**body, "revision": "stale"}).status_code == 400
        assert client.get("/api/auth/me").json()["household_id"] == old
        assert client.post(path, json=body).status_code == 200
        assert "peanut" in client.get("/api/household/members").json()["note"]
        with connect() as db:
            filters = json.loads(db.execute("SELECT prefs_json FROM households WHERE id = ?", (home,)).fetchone()[0])["filters"]
            assert filters["diets"] == (["omnivore"] if keep else ["vegetarian"])
            assert set(filters["allergens"]) == {"peanut", "egg"}
            assert set(filters["avoids"]) == {f"avoid{old}", f"avoid{home}"}
            assert not allowed("Satay", ["peanuts"], blocks_for(filters["diets"], filters["allergens"]))
            for table in ("household_favorites", "household_try_later"):
                assert db.execute(f"SELECT 1 FROM {table} WHERE household_id = ? AND recipe_id = ?", (home, rid)).fetchone()
            hidden = db.execute("SELECT 1 FROM household_hidden_recipes WHERE recipe_id = ?", (rid,)).fetchone()
            assert bool(hidden) == keep
            assert db.execute("SELECT status FROM plans WHERE id = ? AND household_id = ?", (plan, home)).fetchone()[0] == "history"
            assert db.execute("SELECT 1 FROM pantry_items WHERE household_id = ? AND never_shop = 1", (home,)).fetchone()
            assert {"Cake", "vegetarian"} <= {r[0] for r in db.execute("SELECT name FROM recipes WHERE household_id = ?", (home,))}
            assert db.execute("SELECT name FROM household_recipe_edits WHERE recipe_id = ?", (rid,)).fetchone()[0] == "omnivore"
        assert public_taste(snapshots_for_accounts([uid]), signed_in=True)["likes"] == 2


def test_join_from_shared_kitchen_keeps_other_members_data_private(tmp_path):
    with _client(tmp_path) as client:
        def sign_up(name):
            client.post("/api/auth/signup", json={"email": name, "password": "strong-password"})
            hid = client.get("/api/auth/me").json()["household_id"]
            token = client.post("/api/household/invites").json()["token"]
            client.post("/api/auth/logout")
            return hid, token

        new, token = sign_up("next@example.org")
        old, first = sign_up("first@example.org")
        client.post("/api/household/accept-invite", json={
            "token": first, "email": "member@example.org", "password": "strong-password",
        })
        with connect() as db:
            db.execute("INSERT INTO pantry_items (household_id, name) VALUES (?, 'Private')", (old,))
            db.execute("UPDATE households SET prefs_json = ? WHERE id = ?",
                       ('{"filters":{"allergens":["peanut"]}}', old))
        preview = client.post("/api/household/join/review", json={"token": token}).json()
        assert not preview["solo"] and "stays" in preview["summary"]
        assert _review_and_join(client, token).status_code == 200
        assert client.get("/api/auth/me").json()["household_id"] == new
        with connect() as db:
            assert db.execute("SELECT household_id FROM pantry_items WHERE name = 'Private'").fetchone()[0] == old
            assert "peanut" in db.execute("SELECT prefs_json FROM households WHERE id = ?", (old,)).fetchone()[0]
            assert "peanut" not in db.execute("SELECT prefs_json FROM households WHERE id = ?", (new,)).fetchone()[0]
