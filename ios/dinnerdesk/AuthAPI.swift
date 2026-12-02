import Foundation

/// Sign-in, account, and session calls. Typed requests go through `API`.
enum AuthAPI {
  // Keep in sync with app/privacy.py's PRIVACY_VERSION.
  private static let privacyVersion = "2026-12-01"

  static func status() async throws -> AuthStatus { try await API.get("auth/status") }

  static func login(email: String, password: String) async throws {
    let _: Ok = try await API.send(
      "auth/login", method: "POST", body: ["email": email, "password": password])
  }

  static func signup(email: String, password: String, householdName: String, agreedPrivacy: Bool) async throws {
    let _: Ok = try await API.send(
      "auth/signup",
      method: "POST",
      body: [
        "email": email, "password": password, "household_name": householdName,
        "agreed_privacy": agreedPrivacy,
        "privacy_version": privacyVersion,
      ]
    )
  }

  /// The first-open privacy screen's "I understand, continue" (this account, or this guest kitchen).
  static func agreeToPrivacy() async throws {
    let _: Ok = try await API.send(
      "privacy/agree", method: "POST", body: ["privacy_version": privacyVersion])
  }

  /// Emails a reset link if the address has an account. Same answer either way.
  static func forgotPassword(email: String) async throws {
    let _: Ok = try await API.send("auth/forgot-password", method: "POST", body: ["email": email])
  }

  static func logout() async throws {
    let _: Ok = try await API.send("auth/logout", method: "POST")
  }

  static func logoutEverywhere() async throws {
    let _: Ok = try await API.send("auth/logout-everywhere", method: "POST")
  }

  /// Deletes this account; shared-household creators must transfer ownership first.
  static func deleteAccount(password: String) async throws {
    let _: Ok = try await API.send("auth/delete-account", method: "POST", body: ["password": password])
  }

  static func changePassword(current: String, new: String) async throws {
    let _: Ok = try await API.send(
      "auth/change-password",
      method: "POST",
      body: ["current_password": current, "new_password": new]
    )
  }

  /// Emails a confirm link to the signed-in address, or to a new one (needs the password).
  /// The login only changes once that link is opened.
  static func verifyEmail(email: String = "", password: String = "") async throws {
    let _: Ok = try await API.send(
      "auth/verify-email", method: "POST", body: ["email": email, "password": password])
  }

  /// Drops a username account's recovery email.
  static func removeRecoveryEmail(password: String) async throws {
    let _: Ok = try await API.send("auth/remove-recovery-email", method: "POST", body: ["password": password])
  }

  /// Removes the email: the account signs in with this username instead.
  static func useUsername(_ username: String, password: String) async throws {
    let _: Ok = try await API.send(
      "auth/use-username", method: "POST", body: ["username": username, "password": password])
  }
}

nonisolated struct AuthStatus: Decodable, Sendable {
  let required: Bool
  let householdId: Int?
  let authenticated: Bool
  let email: String?
  let hasEmail: Bool?
  let recoveryEmail: String?
  let emailVerified: Bool?
  let admin: Bool?
  /// False until this account or guest kitchen agrees to the current privacy summary. Nil from an
  /// older server, which never blocks.
  let privacyAgreed: Bool?

  /// Why a signed-in account should verify (or add) an email, or nil once it's verified.
  var emailNudge: String? {
    guard authenticated, emailVerified != true else { return nil }
    return hasEmail == false && recoveryEmail == nil
      ? "Your account has no email, so a forgotten password can't be reset."
      : "Your email isn't verified yet, so a password reset can't be sent."
  }
}
