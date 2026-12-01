import SwiftUI

@main
struct dinnerdeskApp: App {
  init() {
    Theme.registerFonts()
    Theme.configureAppearance()
    Copy.validate()
    // Dragging a list closes the keyboard. A tap outside a field does the same.
    UIScrollView.appearance().keyboardDismissMode = .interactive
    
    // Initialize the connectivity bridge on app boot-up
    _ = WatchConnectivityManager.shared
  }

  var body: some Scene {
    WindowGroup {
      ContentView()
        .font(Theme.body)
        .onReceive(
          NotificationCenter.default.publisher(
            for: UIContentSizeCategory.didChangeNotification
          )
        ) { _ in
          Theme.configureAppearance()
        }
    }
  }
}
