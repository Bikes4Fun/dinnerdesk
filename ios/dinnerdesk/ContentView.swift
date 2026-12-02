import SwiftUI
import UIKit

enum AppTab: Hashable {
  case plan, recipes, grocery, prep, more
}

private struct SelectTabKey: EnvironmentKey {
  static let defaultValue: (AppTab) -> Void = { _ in }
}

extension EnvironmentValues {
  var selectTab: (AppTab) -> Void {
    get { self[SelectTabKey.self] }
    set { self[SelectTabKey.self] = newValue }
  }
}

struct ContentView: View {
  /// Prep gets its own tab only when the tab bar has room; otherwise it lives in More.
  static func showsPrepTab(_ textSize: DynamicTypeSize) -> Bool {
    UIScreen.main.bounds.width >= 390 && !textSize.isAccessibilitySize
  }

  @StateObject private var store = Store()
  @Environment(\.dynamicTypeSize) private var textSize
  @State private var navigationIDs: [AppTab: UUID] = [:]
  @State private var tab: AppTab = .plan

  /// Meals on this week's plan that aren't cooked yet.
  private var mealsLeft: Int {
    (store.plan?.slots ?? []).filter { !$0.cooked }.count
  }

  /// Grocery items still to buy (staples and checked items don't count).
  private var itemsLeft: Int {
    store.grocery.filter { !$0.checked && !$0.neverShop }.count
  }

  @Environment(\.scenePhase) private var scenePhase

  var body: some View {
    AuthGate {
      tabs
      .tint(Theme.accent)
      // iOS 18+ cross-fades tab content. Keep switches immediate.
      .animation(nil, value: tab)
      .background {
        InstantTabSwitch {
          showTab(tab)
        }
          .frame(width: 0, height: 0)
      }
      .environmentObject(store)
      .environment(\.selectTab) { showTab($0) }
      .sheet(isPresented: $store.showingProposal) { SuggestedPlanReview().environmentObject(store) }
      .task { await store.loadAll(onlyIfStale: true) }
      .onReceive(NotificationCenter.default.publisher(for: .dinnerdeskAccountChanged)) { _ in
        Task { await store.switchAccount() }
      }
      // Quick start may have approved a plan and saved filters: show them.
      .onReceive(NotificationCenter.default.publisher(for: .dinnerdeskTourFinished)) { _ in
        Task { await store.loadAll() }
      }
      // Coming back while the app is still in memory keeps the tab and screen the person left.
      // A fresh launch starts on Plan, since `tab` isn't saved anywhere.
      .onChange(of: scenePhase) { _, next in
        if next == .active {
          // Coming back to the app: refetch only data older than Freshness.window.
          Task { await store.loadAll(onlyIfStale: true) }
        }
      }
    }
    // The Quick start tour, presented by AuthGate, shows FiltersView too.
    .environmentObject(store)
  }

  private var tabs: some View {
    TabView(selection: Binding(get: { tab }, set: { showTab($0) })) {
      PlanView()
        .id(navigationIDs[.plan])
        .tabItem { Label("Plan", systemImage: "calendar") }
        .badge(mealsLeft)
        .tag(AppTab.plan)
      RecipesView()
        .id(navigationIDs[.recipes])
        .tabItem { Label("Recipes", systemImage: "book") }
        .tag(AppTab.recipes)
      GroceryView()
        .id(navigationIDs[.grocery])
        .tabItem { Label("Grocery", systemImage: "cart") }
        .badge(itemsLeft)
        .tag(AppTab.grocery)
      if Self.showsPrepTab(textSize) {
        NavigationStack { PrepView() }
          .id(navigationIDs[.prep])
          .tabItem { Label("Prep", systemImage: "list.bullet.clipboard") }
          .tag(AppTab.prep)
      }
      MoreView()
        .id(navigationIDs[.more])
        .tabItem { Label("More", systemImage: "ellipsis.circle") }
        .tag(AppTab.more)
    }
  }

  /// Reset the destination before showing it, including when the current tab is tapped.
  /// Tab-bar taps and in-app links use the same transition so no detail can survive a return.
  private func showTab(_ next: AppTab) {
    var transaction = Transaction(animation: nil)
    transaction.disablesAnimations = true
    withTransaction(transaction) {
      navigationIDs[next] = UUID()
      store.error = nil
      store.proposalError = nil
      store.showingProposal = false
      tab = next
    }
  }
}

/// Stops UITabBarController's cross-fade. SwiftUI's `.animation(nil)` does not reach it.
private struct InstantTabSwitch: UIViewRepresentable {
  let onReselect: () -> Void
  func makeUIView(context: Context) -> TabSwitchProbe {
    context.coordinator.onReselect = onReselect
    let view = TabSwitchProbe()
    view.isHidden = true
    view.isUserInteractionEnabled = false
    view.onWindow = { [weak view] in context.coordinator.install(from: view) }
    return view
  }

  func updateUIView(_ uiView: TabSwitchProbe, context: Context) {
    context.coordinator.onReselect = onReselect
    uiView.onWindow = { [weak uiView] in context.coordinator.install(from: uiView) }
    context.coordinator.install(from: uiView)
  }

  func makeCoordinator() -> Coordinator { Coordinator() }

  final class Coordinator: NSObject, UITabBarControllerDelegate {
    var onReselect: (() -> Void)?
    private var next: (any UITabBarControllerDelegate)?
    private var nextObject: NSObject?
    private var checkingResponds = false

    func install(from view: UIView?) {
      guard let tabBar = view?.nearestTabBarController() else { return }
      let appearance = tabBar.tabBar.standardAppearance.copy()
      for layout in [appearance.stackedLayoutAppearance, appearance.inlineLayoutAppearance, appearance.compactInlineLayoutAppearance] {
        layout.normal.titleTextAttributes[.font] = UIFont.systemFont(ofSize: 10, weight: .regular)
        layout.selected.titleTextAttributes[.font] = UIFont.systemFont(ofSize: 10, weight: .bold)
      }
      tabBar.tabBar.standardAppearance = appearance
      tabBar.tabBar.scrollEdgeAppearance = appearance
      if tabBar.delegate === self { return }
      guard let existing = tabBar.delegate as? NSObject else { return }
      next = tabBar.delegate
      nextObject = existing
      tabBar.delegate = self
    }

    func tabBarController(_ tabBarController: UITabBarController, shouldSelectTab tab: UITab)
      -> Bool
    {
      guard tabBarController.selectedTab !== tab else {
        let allowed = next?.tabBarController?(tabBarController, shouldSelectTab: tab) ?? true
        if allowed { onReselect?() }
        return allowed
      }
      let allowed = next?.tabBarController?(tabBarController, shouldSelectTab: tab) ?? true
      guard allowed else { return false }
      let previous = tabBarController.selectedTab
      UIView.performWithoutAnimation {
        tabBarController.selectedTab = tab
      }
      next?.tabBarController?(tabBarController, didSelectTab: tab, previousTab: previous)
      return false
    }

    func tabBarController(
      _ tabBarController: UITabBarController,
      shouldSelect viewController: UIViewController
    ) -> Bool {
      guard tabBarController.selectedViewController !== viewController else {
        let allowed = next?.tabBarController?(tabBarController, shouldSelect: viewController) ?? true
        if allowed { onReselect?() }
        return allowed
      }
      let allowed = next?.tabBarController?(tabBarController, shouldSelect: viewController) ?? true
      guard allowed else { return false }
      UIView.performWithoutAnimation {
        tabBarController.selectedViewController = viewController
      }
      next?.tabBarController?(tabBarController, didSelect: viewController)
      return false
    }

    override func responds(to aSelector: Selector!) -> Bool {
      if super.responds(to: aSelector) { return true }
      if checkingResponds { return false }
      checkingResponds = true
      let answer = nextObject?.responds(to: aSelector) ?? false
      checkingResponds = false
      return answer
    }

    override func forwardingTarget(for aSelector: Selector!) -> Any? {
      if super.responds(to: aSelector) { return nil }
      return nextObject
    }
  }
}

private final class TabSwitchProbe: UIView {
  var onWindow: (() -> Void)?

  override func didMoveToWindow() {
    super.didMoveToWindow()
    guard window != nil else { return }
    onWindow?()
  }
}

extension UIView {
  fileprivate func nearestTabBarController() -> UITabBarController? {
    var responder: UIResponder? = self
    while let current = responder {
      if let tabBar = current as? UITabBarController { return tabBar }
      if let controller = current as? UIViewController, let tabBar = controller.tabBarController {
        return tabBar
      }
      responder = current.next
    }
    guard let root = window?.rootViewController else { return nil }
    return Self.findTabBar(in: root)
  }

  private static func findTabBar(in controller: UIViewController) -> UITabBarController? {
    if let tabBar = controller as? UITabBarController { return tabBar }
    for child in controller.children {
      if let found = findTabBar(in: child) { return found }
    }
    return nil
  }
}

func dismissKeyboard() {
  UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
}

extension View {
  /// Tap outside a text field closes the keyboard, without stealing button taps.
  func dismissKeyboardOnTap() -> some View {
    background(KeyboardDismissInstaller())
  }
}

private struct KeyboardDismissInstaller: UIViewRepresentable {
  func makeUIView(context: Context) -> UIView {
    let view = UIView(frame: .zero)
    view.isUserInteractionEnabled = false
    DispatchQueue.main.async { context.coordinator.install(on: view) }
    return view
  }

  func updateUIView(_ uiView: UIView, context: Context) {
    context.coordinator.install(on: uiView)
  }

  func makeCoordinator() -> Coordinator { Coordinator() }

  final class Coordinator: NSObject, UIGestureRecognizerDelegate {
    func install(on view: UIView) {
      guard let window = view.window else { return }
      if window.gestureRecognizers?.contains(where: { $0.name == "dinnerdesk.dismissKeyboard" }) == true {
        return
      }
      let tap = UITapGestureRecognizer(target: self, action: #selector(dismiss))
      tap.name = "dinnerdesk.dismissKeyboard"
      tap.cancelsTouchesInView = false
      tap.delegate = self
      window.addGestureRecognizer(tap)
    }

    @objc func dismiss() { dismissKeyboard() }

    func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer, shouldReceive touch: UITouch) -> Bool {
      var view = touch.view
      while let current = view {
        if current is UITextField || current is UITextView { return false }
        view = current.superview
      }
      return true
    }

    func gestureRecognizer(
      _ gestureRecognizer: UIGestureRecognizer,
      shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer
    ) -> Bool { true }
  }
}

/// Password field with a control to show or hide what was typed.
struct PasswordField: View {
  let title: String
  @Binding var text: String
  var contentType: UITextContentType = .password
  @State private var revealed = false

  init(_ title: String, text: Binding<String>, contentType: UITextContentType = .password) {
    self.title = title
    self._text = text
    self.contentType = contentType
  }

  var body: some View {
    HStack(spacing: 8) {
      Group {
        if revealed {
          TextField(title, text: $text)
        } else {
          SecureField(title, text: $text)
        }
      }
      .frame(maxWidth: .infinity, alignment: .leading)
      .textContentType(contentType)
      .textInputAutocapitalization(.never)
      .autocorrectionDisabled()
      Button {
        revealed.toggle()
      } label: {
        Image(systemName: revealed ? "eye.slash" : "eye")
          .foregroundStyle(Theme.muted)
      }
      .buttonStyle(.plain)
      .accessibilityLabel(Copy.text(revealed ? "ui.hide.password" : "ui.show.password"))
    }
  }
}

#Preview {
  ContentView()
}
