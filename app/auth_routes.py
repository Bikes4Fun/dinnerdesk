from __future__ import annotations

import json
import logging
import os

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from app.auth import _authenticate, leave_household, join_household, delete_household, manage_member
from app.auth import record_device
from app.auth import SESSION_COOKIE, SESSION_TTL_DAYS, AuthError, has_email, is_admin, session_info
from app.auth import accept_invite as do_accept_invite
from app.auth import change_password as do_change_password
from app.auth import finish_password_reset, reset_address, reset_address_for, start_password_reset
from app.auth import finish_email_verification, start_email_verification, use_username as do_use_username
from app.auth import remove_recovery_email as do_remove_recovery_email, verify_password
from app.auth import create_invite as do_create_invite
from app.auth import delete_account as do_delete_account
from app.auth import clear_data as do_clear_data, delete_guest_kitchen
from app.auth import invite_info as do_invite_info
from app.auth import list_members as do_list_members
from app.auth import login as do_login
from app.auth import logout as do_logout
from app.auth import logout_everywhere as do_logout_everywhere
from app.auth import remove_member as do_remove_member
from app.auth import signup as do_signup
from app.deps import auth_required, guest_household, GUEST_COOKIE, DbDep, HhDep, UserDep
from app.taste_lab import household_filters
from app import privacy
from app.mailer import mail_ready, reset_link, send_reset_email, send_verify_email, verify_link

log = logging.getLogger("dinnerdesk.auth")
router = APIRouter()

_default_secure = "1" if os.environ.get("RAILWAY_ENVIRONMENT") else "0"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", _default_secure) == "1"

ERROR_MESSAGES = {
    "invalid_email": "Enter a valid email address.",
    "password_too_short": "Password must be at least 8 characters.",
    "invalid_username": "Usernames are 3 to 30 letters, numbers, dots, dashes or underscores.",
    "email_taken": "An account with that email or username already exists.",
    "invalid_credentials": "That email or username, or the password, didn't work.",
    "email_required_to_invite": "You need an account with an email to invite people, so your household can recover your password.",
    "account_locked": "Too many failed attempts. Try again in a few minutes.",
    "not_authenticated": "Please sign in again.",
    "review_required": "Review the household again before joining. Update your app if needed.",
    "invite_invalid": "This invite link isn't valid.",
    "invite_used": "This invite has already been used.",
    "invite_expired": "This invite has expired -- ask for a new one.",
    "last_member": "You can't remove the last member of a household.",
    "not_found": "That member wasn't found.",
    "reset_invalid": "This reset link isn't valid or was already used. Ask for a new one.",
    "reset_expired": "This reset link has expired. Ask for a new one.",
    "household_forbidden": "Only the household creator or an admin can do this.",
    "successor_required": "Choose a new household creator before leaving or deleting your account.",
    "invalid_role": "Choose another member and a valid role.",
    "already_member": "You already belong to this household.",
    "wrong_password": "That password isn't right.",
    "invalid_clear": "Choose what to clear: Taste Lab history, meal ratings or prep votes.",
    "not_a_guest": "This kitchen belongs to an account. Delete it from Account & security.",
    "verify_invalid": "This confirm link isn't valid or was already used. Send a new one from Settings.",
    "verify_expired": "This confirm link has expired. Send a new one from Settings.",
    "verify_limit": "Too many confirm emails this hour. Try again later.",
    "privacy_not_agreed": "Tick the box to agree to the Privacy Policy before creating an account.",
}


def _password(value: SecretStr | str) -> str:
    """Plain password for auth checks. SecretStr keeps it out of logs/repr (CodeQL #6)."""
    return value.get_secret_value() if isinstance(value, SecretStr) else value


class PasswordBody(BaseModel):
    password: SecretStr


class ForgotPasswordBody(BaseModel):
    email: str


class ResetPasswordBody(BaseModel):
    token: str
    password: SecretStr


class SignupBody(BaseModel):
    email: str
    password: SecretStr
    household_name: str = "My household"
    # The privacy checkbox. None means an older app that predates the checkbox: the account is
    # made, and the agreement screen asks on the next open instead. False is refused.
    agreed_privacy: bool | None = None
    privacy_version: str | None = None


class LoginBody(BaseModel):
    email: str
    password: SecretStr


class ChangePasswordBody(BaseModel):
    current_password: SecretStr
    new_password: SecretStr


class DeleteAccountBody(BaseModel):
    password: SecretStr


class ClearDataBody(BaseModel):
    kinds: list[str]


class VerifyEmailBody(BaseModel):
    email: str = ""
    password: SecretStr = SecretStr("")


class ConfirmEmailBody(BaseModel):
    token: str


class UseUsernameBody(BaseModel):
    username: str
    password: SecretStr


class JoinHouseholdBody(BaseModel):
    token: str
    revision: str = ""
    keep: bool = False
    restore: list[int] = []


class AcceptInviteBody(JoinHouseholdBody):
    email: str
    password: SecretStr
    existing: bool = False
    agreed_privacy: bool | None = None  # As in SignupBody; only asked when making a new account.
    privacy_version: str | None = None


class PrivacyAgreementBody(BaseModel):
    privacy_version: str


def _record_signup_agreement(conn, token: str, agreed: bool | None, version: str | None) -> None:
    if agreed and version == privacy.PRIVACY_VERSION:
        user = session_info(conn, token)
        privacy.record(conn, user["household_id"], user["user_id"])
        conn.commit()


def _set_session_cookie(response: Response, token: str, request: Request, conn) -> None:
    record_device(conn, token, request.headers.get("user-agent", ""), request.headers.get("x-dinnerdesk-app", ""))
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=SESSION_TTL_DAYS * 24 * 3600,
        path="/",
    )


def _auth_error(e: AuthError, status: int) -> HTTPException:
    return HTTPException(
        status,
        {
            "error": "auth",
            "detail": e.detail,
            "message": ERROR_MESSAGES.get(e.detail, "Something went wrong."),
        },
    )


@router.post("/auth/signup")
def signup(body: SignupBody, request: Request, response: Response, conn=DbDep):
    if body.agreed_privacy is False:
        raise _auth_error(AuthError("privacy_not_agreed"), 400)
    try:
        guest_id = guest_household(conn, request.cookies.get(GUEST_COOKIE))
        token = do_signup(conn, body.email, _password(body.password), body.household_name, guest_id)
        if guest_id is not None:
            # Account creation keeps the guest kitchen, but revokes anonymous access to it.
            conn.execute("DELETE FROM guest_sessions WHERE household_id = ?", (guest_id,))
            if conn.execute("SELECT to_regclass('taste_people') AS name").fetchone()["name"]:
                user = session_info(conn, token)
                conn.execute("UPDATE taste_people SET account_id = ? WHERE account_id = ?",
                             (str(user["user_id"]), f"guest:{guest_id}"))
            conn.commit()
            response.delete_cookie(GUEST_COOKIE, path="/")
    except AuthError as e:
        raise _auth_error(e, 400)
    _record_signup_agreement(conn, token, body.agreed_privacy, body.privacy_version)
    _set_session_cookie(response, token, request, conn)
    return {"ok": True}


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, conn=DbDep):
    try:
        token = do_login(conn, body.email, _password(body.password))
    except AuthError as e:
        status = 423 if e.detail == "account_locked" else 401
        raise _auth_error(e, status)
    _set_session_cookie(response, token, request, conn)
    return {"ok": True}


@router.post("/auth/logout")
def logout(request: Request, response: Response, conn=DbDep):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        do_logout(conn, token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/logout-everywhere")
def logout_everywhere(response: Response, conn=DbDep, user_id=UserDep):
    do_logout_everywhere(conn, user_id)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/support")
def support():
    """Public contact details for the /support page. Set SUPPORT_EMAIL on the server."""
    return {"email": (os.environ.get("SUPPORT_EMAIL") or "").strip()}


@router.post("/auth/delete-account")
def delete_account(body: DeleteAccountBody, response: Response, conn=DbDep, user_id=UserDep):
    """Delete the signed-in account (#65). Asks for the password again so a borrowed, unlocked
    phone can't do it. Signs out everywhere: every session belonged to the deleted account."""
    try:
        household_deleted = do_delete_account(conn, user_id, _password(body.password))
    except AuthError as e:
        raise _auth_error(e, 400)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True, "household_deleted": household_deleted}


@router.post("/data/clear")
def clear_data(body: ClearDataBody, request: Request, conn=DbDep, household_id: int = HhDep):
    """Clear Taste Lab history, meal ratings or prep votes, keeping the account (#101)."""
    row = session_info(conn, request.cookies.get(SESSION_COOKIE))
    if "taste_lab" in body.kinds:
        # Old Taste Lab filters live in its records; fold them into Settings first so clearing
        # history doesn't drop an allergy.
        household_filters(conn, household_id)
    try:
        do_clear_data(conn, household_id, row["user_id"] if row else None, body.kinds)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


@router.post("/guest/delete-kitchen")
def delete_guest(request: Request, response: Response, conn=DbDep):
    """A guest deletes their kitchen from the server, not just the cookie (#101). The next
    visit starts a fresh, empty kitchen."""
    if session_info(conn, request.cookies.get(SESSION_COOKIE)):
        raise _auth_error(AuthError("not_a_guest"), 400)
    household_id = guest_household(conn, request.cookies.get(GUEST_COOKIE))
    if household_id is not None:
        try:
            delete_guest_kitchen(conn, household_id)
        except AuthError:
            raise _auth_error(AuthError("not_a_guest"), 400)
    response.delete_cookie(GUEST_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/status")
def status(request: Request, conn=DbDep, household_id: int = HhDep):
    token = request.cookies.get(SESSION_COOKIE)
    row = session_info(conn, token)
    email = row["email"] if row else None
    return {
        "required": auth_required(),
        "authenticated": row is not None,
        "household_id": household_id,
        "email": email,
        "has_email": has_email(email),
        "recovery_email": row["recovery_email"] if row else None,
        "email_verified": bool(row and row["email_verified_at"]),
        "admin": is_admin(row),
        # The first-open privacy screen shows until this account (or guest kitchen) agrees to
        # the current version (app/privacy.py).
        "privacy_version": privacy.PRIVACY_VERSION,
        "privacy_agreed": privacy.agreed(conn, household_id, row["user_id"] if row else None),
    }


@router.post("/privacy/agree")
def agree_to_privacy(request: Request, body: PrivacyAgreementBody | None = None, conn=DbDep, household_id: int = HhDep):
    """The first-open screen's "I understand, continue": records the current version for this
    account, or for this guest kitchen when nobody is signed in."""
    if body is None or body.privacy_version != privacy.PRIVACY_VERSION:
        raise HTTPException(400, "Open the latest version of Dinnerdesk to review the updated privacy summary.")
    row = session_info(conn, request.cookies.get(SESSION_COOKIE))
    user_id = row["user_id"] if row else None
    if not privacy.agreed(conn, household_id, user_id):
        privacy.record(conn, household_id, user_id)
        conn.commit()
    return {"ok": True, "privacy_version": privacy.PRIVACY_VERSION}


@router.get("/auth/me")
def me(request: Request, conn=DbDep):
    token = request.cookies.get(SESSION_COOKIE)
    row = session_info(conn, token)
    if row is None:
        raise HTTPException(401, {"error": "auth", "detail": "not_authenticated"})
    return {
        "user_id": row["user_id"],
        "household_id": row["household_id"],
        "email": row["email"],
        "has_email": has_email(row["email"]),
        "recovery_email": row["recovery_email"],
        "email_verified": bool(row["email_verified_at"]),
        "admin": is_admin(row),
    }


@router.post("/auth/change-password")
def change_password(body: ChangePasswordBody, request: Request, response: Response, conn=DbDep, user_id=UserDep):
    try:
        do_change_password(conn, user_id, _password(body.current_password), _password(body.new_password))
    except AuthError as e:
        raise _auth_error(e, 400)
    row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
    token = do_login(conn, row["email"], _password(body.new_password))
    _set_session_cookie(response, token, request, conn)
    return {"ok": True}


@router.post("/auth/remove-recovery-email")
def remove_recovery_email(body: PasswordBody, conn=DbDep, user_id=UserDep):
    try:
        do_remove_recovery_email(conn, user_id, _password(body.password))
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotPasswordBody, conn=DbDep):
    # Same answer whether or not the email or username has an account, or a recovery email on
    # file. Email being down is checked first, for everyone, so the cook hears about it without
    # learning whether the account exists.
    if not mail_ready():
        log.error("Password reset requested but email isn't configured (RESEND_API_KEY, MAIL_FROM, PUBLIC_URL)")
        raise _mail_down()
    email = (body.email or "").strip().lower()
    to = reset_address_for(conn, email)
    token = start_password_reset(conn, email)
    if token:
        try:
            send_reset_email(to, reset_link(token))
        except Exception:
            log.exception("Password reset email failed to send")
            raise _mail_down()
    return {"ok": True}


def _mail_down(what: str = "password reset") -> HTTPException:
    return HTTPException(503, {
        "error": "mail",
        "detail": "mail_unavailable",
        "message": f"We can't send email right now, so {what} isn't working. "
                   "Please try again later, or contact Dinnerdesk support.",
    })


@router.post("/auth/verify-email")
def verify_email(body: VerifyEmailBody, conn=DbDep, user_id=UserDep):
    """Email a confirm link to the account's reset address, or to a new one (which needs the
    password). Nothing changes until the link is opened, so a mistyped address changes nothing.
    A username account keeps its username; the address becomes its recovery email."""
    row = conn.execute("SELECT email, recovery_email, password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    current = reset_address(row)
    email = (body.email or "").strip().lower() or current or row["email"]
    if email != current and not verify_password(_password(body.password), row["password_hash"]):
        raise _auth_error(AuthError("wrong_password"), 400)
    if not mail_ready():
        log.error("Email confirm requested but email isn't configured (RESEND_API_KEY, MAIL_FROM, PUBLIC_URL)")
        raise _mail_down("email confirmation")
    try:
        token = start_email_verification(conn, user_id, email)
    except AuthError as e:
        raise _auth_error(e, 400)
    if not token:
        raise _auth_error(AuthError("verify_limit"), 429)
    try:
        send_verify_email(email, verify_link(token))
    except Exception:
        log.exception("Confirm email failed to send")
        raise _mail_down("email confirmation")
    return {"ok": True, "email": email}


@router.post("/auth/confirm-email")
def confirm_email(body: ConfirmEmailBody, conn=DbDep):
    try:
        email = finish_email_verification(conn, body.token)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True, "email": email}


@router.post("/auth/use-username")
def use_username(body: UseUsernameBody, conn=DbDep, user_id=UserDep):
    """Remove the account's email by signing in with a username instead."""
    try:
        do_use_username(conn, user_id, _password(body.password), body.username)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


@router.post("/auth/reset-password")
def reset_password(body: ResetPasswordBody, request: Request, response: Response, conn=DbDep):
    try:
        token = finish_password_reset(conn, body.token, _password(body.password))
    except AuthError as e:
        raise _auth_error(e, 400)
    _set_session_cookie(response, token, request, conn)
    return {"ok": True}


@router.post("/household/invites")
def create_invite(conn=DbDep, household_id=HhDep, user_id=UserDep):
    try:
        token = do_create_invite(conn, household_id, user_id)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"token": token, "expires_in_days": 7}


@router.get("/household/invites/{token}")
def preview_invite(token: str, conn=DbDep):
    try:
        row = do_invite_info(conn, token)
    except AuthError as e:
        raise _auth_error(e, 404 if e.detail == "invite_invalid" else 410)
    return {"household_name": row["household_name"]}


@router.post("/household/accept-invite")
def accept_invite(body: AcceptInviteBody, request: Request, response: Response, conn=DbDep):
    if not body.existing and body.agreed_privacy is False:
        raise _auth_error(AuthError("privacy_not_agreed"), 400)
    try:
        token = do_accept_invite(conn, body.token, body.email, _password(body.password), body.existing, body)
    except AuthError as e:
        raise _auth_error(e, 400)
    if not body.existing:
        _record_signup_agreement(conn, token, body.agreed_privacy, body.privacy_version)
    _set_session_cookie(response, token, request, conn)
    return {"ok": True}


@router.get("/household/members")
def members(conn=DbDep, household_id=HhDep):
    rows = do_list_members(conn, household_id)
    home = conn.execute("SELECT prefs_json FROM households WHERE id = ?", (household_id,)).fetchone()
    return {
        "note": json.loads(home["prefs_json"]).get("join_note", ""),
        "members": [
            {"id": r["id"], "email": r["email"], "joined_at": r["created_at"], "household_role": r["household_role"]} for r in rows
        ]
    }


@router.delete("/household/members/{target_user_id}")
def remove_member(target_user_id: int, conn=DbDep, household_id=HhDep, user_id=UserDep):
    if target_user_id == user_id:
        raise HTTPException(
            400,
            {
                "error": "auth",
                "detail": "cant_remove_self",
                "message": "Use Leave household to keep your account and start a solo household.",
            },
        )
    try:
        do_remove_member(conn, household_id, target_user_id, user_id)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


class HouseholdRoleBody(BaseModel):
    role: str


@router.post("/household/leave")
def leave(conn=DbDep, user_id=UserDep):
    try:
        leave_household(conn, user_id)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


@router.post("/household/join/review")
def join_review(body: JoinHouseholdBody, conn=DbDep, user_id=UserDep):
    try:
        return join_household(conn, user_id, body.token, preview=True)
    except AuthError as e:
        raise _auth_error(e, 400)


@router.post("/household/accept-invite/review")
def existing_review(body: AcceptInviteBody, conn=DbDep):
    try:
        do_invite_info(conn, body.token)
        user = _authenticate(conn, body.email, _password(body.password))
        return join_household(conn, user["id"], body.token, preview=True)
    except AuthError as e:
        raise _auth_error(e, 400)


@router.post("/household/join")
def join(body: JoinHouseholdBody, conn=DbDep, user_id=UserDep):
    try:
        join_household(conn, user_id, body.token, body)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


@router.post("/household/delete")
def delete_home(body: DeleteAccountBody, conn=DbDep, user_id=UserDep):
    try:
        delete_household(conn, user_id, _password(body.password))
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}


@router.put("/household/members/{target_user_id}/role")
def change_role(target_user_id: int, body: HouseholdRoleBody, conn=DbDep, user_id=UserDep):
    try:
        manage_member(conn, user_id, target_user_id, body.role)
    except AuthError as e:
        raise _auth_error(e, 400)
    return {"ok": True}
