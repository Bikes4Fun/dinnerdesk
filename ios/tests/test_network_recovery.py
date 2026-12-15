"""Compile real API/Session code with mocked auth responses; no server or simulator needed."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1] / "dinnerdesk"
session = (root / "AuthView.swift").read_text().split("@MainActor", 1)[1].split("/// Wrap the app", 1)[0]
with tempfile.TemporaryDirectory() as directory:
    scratch = Path(directory)
    (scratch / "Session.swift").write_text('import Foundation\nimport Combine\n' + '@MainActor' + session)
    (scratch / "Check.swift").write_text(r'''
import Foundation
struct AuthStatus {
  let authenticated: Bool
  var email: String? = nil
  var householdId: Int? = 1
  var privacyAgreed: Bool? = nil
}
// Stand-ins for the app types Session talks to.
final class WatchConnectivityManager {
  static let shared = WatchConnectivityManager()
  func publishSession() {}
}
enum TourView {
  static func isDue(_ prefs: [String: Any]) -> Bool { prefs["tour_done"] == nil }
}
enum FeedbackTipView {
  static func isBeta() async -> Bool { false }
}
@MainActor enum AuthAPI {
  static var responses: [Result<AuthStatus, Error>] = []
  static func status() async throws -> AuthStatus { try responses.removeFirst().get() }
  static func logout() async throws {}
}
@MainActor enum KitchenAPI {
  static var response: Result<[String: Any], Error> = .success(["tour_done": true])
  static func prefs() async throws -> [String: Any] { try response.get() }
  static func message(_ error: Error) -> String { error.localizedDescription }
}
@main struct Check {
  @MainActor static func main() async {
    let session = Session()
    AuthAPI.responses = [.failure(URLError(.networkConnectionLost)), .success(AuthStatus(authenticated: true))]
    await session.refresh()
    precondition(session.status == nil && session.loadError != nil)
    await session.refresh()
    precondition(session.status?.authenticated == true && session.loadError == nil)
    AuthAPI.responses = [.failure(URLError(.networkConnectionLost)), .success(AuthStatus(authenticated: true))]
    await session.refresh()
    precondition(session.status?.authenticated == true && session.loadError != nil)
    await session.refresh()
    precondition(session.status?.authenticated == true && session.loadError == nil)
    AuthAPI.responses = [.failure(URLError(.cancelled))]
    await session.refresh()
    precondition(session.status?.authenticated == true && session.loadError == nil)
    KitchenAPI.response = .failure(CancellationError())
    await session.checkTour()
    precondition(session.loadError == nil && !session.showTour)
    KitchenAPI.response = .success([:])
    await session.checkTour()
    precondition(session.showTour)
    UserDefaults.standard.register(defaults: ["dinnerdesk.tourBuild": "previous-build", "dinnerdesk.feedbackTipSeen": true])
    let returningSession = Session()
    AuthAPI.responses = [.success(AuthStatus(authenticated: true))]
    KitchenAPI.response = .success(["tour_done": true, "tour_version": 2])
    await returningSession.refresh()
    await returningSession.checkTour()
    precondition(!returningSession.showTour && !returningSession.showWhatsNew)
    var fatalNotifications = 0
    let observer = NotificationCenter.default.addObserver(forName: Notification.Name("dinnerdeskFailure"), object: nil, queue: nil) { _ in fatalNotifications += 1 }
    API.reportFailure(URLError(.networkConnectionLost))
    API.reportFailure(URLError(.timedOut))
    API.reportFailure(URLError(.cancelled))
    API.reportFailure(APIError.http(503, ""))
    precondition(fatalNotifications == 0)
    NotificationCenter.default.removeObserver(observer)
    print("PASS: startup retry, retained session, cancellation, tour retry, no build-triggered popup, no fatal request notifications")
  }
}
''')
    subprocess.run(["xcrun", "swiftc", "-module-cache-path", str(scratch / "cache"), str(root / "API.swift"), str(root / "ResponseCache.swift"), str(scratch / "Session.swift"), str(scratch / "Check.swift"), "-o", str(scratch / "check")], check=True)
    subprocess.run([str(scratch / "check")], check=True)
