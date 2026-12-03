import SwiftUI
import PhotosUI

private enum RecipeListKind: String, CaseIterable, Identifiable {
  case suggestions, fav, tryLater, popular, mine, simple, budget, pantry, sauces, comingSoon, hidden, all
  var id: String { rawValue }

  var title: String {
    switch self {
    case .suggestions: "Suggestions"
    case .fav: Copy.text("ui.your.favorites")
    case .tryLater: Copy.text("ui.to.try.2")
    case .popular: Copy.text("ui.most.popular")
    case .mine: Copy.text("ui.your.recipes")
    case .simple: Copy.text("ui.super.simple")
    case .budget: Copy.text("ui.budget.friendly")
    case .pantry: Copy.text("ui.uses.pantry")
    case .sauces: "Sauces & dressings"
    case .comingSoon: Copy.text("ui.coming.soon")
    case .hidden: "Hidden"
    case .all: Copy.text("ui.all.recipes")
    }
  }
}

/// Two columns of recipe cards; one at accessibility text sizes so names don't break mid-word.
private func recipeColumns(_ typeSize: DynamicTypeSize) -> [GridItem] {
  let column = GridItem(.flexible(), spacing: 12, alignment: .top)
  return typeSize.isAccessibilitySize ? [column] : [column, column]
}

struct RecipesView: View {
  @EnvironmentObject private var store: Store
  @Environment(\.dynamicTypeSize) private var typeSize
  @State private var suggestedIds: [Int] = []
  @State private var query = ""
  @State private var searchOpen = false
  @State private var searchTask: Task<Void, Never>?
  @State private var list: RecipeListKind?
  @State private var filters: Set<RecipeSearchFilter> = []
  /// Pantry items you have, for the "Uses pantry" filter. Loaded when that chip is tapped.
  @State private var pantryHave: Set<String> = []
  @State private var hiddenRecipes: [RecipeSummary] = []

  private var searching: Bool {
    !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !filters.isEmpty
  }

  var body: some View {
    NavigationStack {
      VStack(spacing: 0) {
        TabHeader("Recipes") {
          HeaderIconButton(Copy.text("ui.search.recipes"), systemImage: "magnifyingglass") {
            searchOpen.toggle()
            if !searchOpen {
              query = ""
              searchTask?.cancel()
              Task { await store.searchRecipes("") }
            }
          }
        }
        if searchOpen {
          TextField(store.recipeTotal.map { "Search \($0) recipes or ingredients" } ?? Copy.text("ui.search.recipes.or.ingredients"), text: $query)
            .textFieldStyle(.plain)
            .font(Theme.body)
            .padding(12)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Theme.line))
            .padding(.horizontal, 16)
            .padding(.bottom, 12)
            .onChange(of: query) { _, q in
              searchTask?.cancel()
              searchTask = Task {
                try? await Task.sleep(for: .milliseconds(280))
                guard !Task.isCancelled else { return }
                if filters.contains(.hidden) {
                  hiddenRecipes = await store.loadHiddenRecipes()
                } else {
                  await store.searchRecipes(q)
                }
              }
            }
        }

      ScrollView {
        LazyVStack(alignment: .leading, spacing: 24) {
          if let err = store.error {
            ErrorBanner(message: err)
              .padding(.horizontal, 16)
          }
          filterChips
          if searching {
            recipeGrid(searchRows, empty: query.isEmpty ? Copy.text("ui.no.recipes") : Copy.text("ui.no.matches"))
              .padding(.horizontal, 16)
          } else {
            browseHome
          }
        }
        .padding(.vertical)
      }
      .background(Theme.bg)
      // .navigationTitle("Recipes")
      // .largeNavigationTitle()
      // .searchable(
      //   text: $query,
      //   placement: .toolbar,
      //   prompt: "Search recipes or ingredients"
      //   )
      // .onChange(of: query) { _, q in
      //   searchTask?.cancel()
      //   searchTask = Task {
      //     try? await Task.sleep(for: .milliseconds(280))
      //     guard !Task.isCancelled else { return }
      //     if filters.contains(.hidden) {
      //       hiddenRecipes = await store.loadHiddenRecipes()
      //     } else {
      //       await store.searchRecipes(q)
      //     }
      //   }
      // }
      .navigationDestination(item: $list) { kind in
        RecipeGridPage(title: kind.title, recipes: rows(for: kind))
      }
      .refreshable {
        await store.searchRecipes(query)
        hiddenRecipes = await store.loadHiddenRecipes()
        if let suggestions: RecipeSuggestions = try? await API.get("suggestions/recipes", reportErrors: false) { suggestedIds = suggestions.recipeIds }
      }
      .task {
        hiddenRecipes = await store.loadHiddenRecipes(onlyIfStale: true)
      }
      .task {
        // For the "Uses pantry" section and filter, as on web.
        if let items = try? await KitchenAPI.pantry() { pantryHave = PantryMatch.have(items) }
      }
      PlanStrip()
      }
    }
    // Outside the NavigationStack, so one bar serves browse and the See all grids (#35).
    .planToast()
  }

  @ViewBuilder
  private var browseHome: some View {
    if !suggestedIds.isEmpty { browseSection("Suggestions", rows: rows(for: .suggestions), seeAll: .suggestions) }
    browseSection(
      Copy.text("ui.your.favorites.2"), rows: favorites, seeAll: .fav, empty: Copy.text("ui.heart.a.recipe.to.keep"))
    if !toTry.isEmpty {
      browseSection(Copy.text("ui.to.try.2"), rows: toTry, seeAll: .tryLater)
    }
    browseSection(Copy.text("ui.create.from.a.template"), rows: [], seeAll: .all, empty: Copy.text("ui.coming.soon"))
      .opacity(0.65)
    if !popular.isEmpty {
      browseSection(Copy.text("ui.most.popular.2"), rows: popular, seeAll: .popular)
    }
    if !mine.isEmpty {
      browseSection(Copy.text("ui.your.recipes.2"), rows: mine, seeAll: .mine)
    }
    if !simple.isEmpty {
      browseSection(Copy.text("ui.super.simple"), rows: simple, seeAll: .simple)
    }
    if !collections.budget.isEmpty {
      browseSection(Copy.text("ui.budget.friendly"), rows: collections.budget, seeAll: .budget)
    }
    if !collections.pantry.isEmpty {
      browseSection(Copy.text("ui.uses.pantry"), rows: collections.pantry, seeAll: .pantry)
    }
    if !sauces.isEmpty {
      browseSection("Sauces & dressings", rows: sauces, seeAll: .sauces)
    }
    if !comingSoon.isEmpty {
      browseSection(Copy.text("ui.coming.soon"), rows: comingSoon, seeAll: .comingSoon)
    }
    browseSection(Copy.text("ui.all.recipes"), rows: rows(for: .all), seeAll: .all, empty: Copy.text("ui.no.recipes"))
  }

  private func seeAllButton(_ title: String, _ kind: RecipeListKind) -> some View {
    Button(Copy.text("ui.see.all")) { list = kind }
      .font(Theme.action)
      .foregroundStyle(Theme.accent)
      .frame(minHeight: 44)
      .contentShape(Rectangle())
      .accessibilityLabel("See all \(title)")
  }

  private func browseSection(
    _ title: String, rows: [RecipeSummary], seeAll: RecipeListKind, empty: String? = nil
  ) -> some View {
    VStack(alignment: .leading, spacing: 12) {
      Group {
        if rows.isEmpty {
          Text(title)
            .font(Theme.title)
            .foregroundStyle(Theme.ink)
        } else {
          // One link style everywhere: "See all" (no chevron). It sits beside the title when
          // both fit on one line; at large text it moves under the title, which wraps.
          ViewThatFits(in: .horizontal) {
            HStack {
              Text(title)
                .font(Theme.title)
                .foregroundStyle(Theme.ink)
                .lineLimit(1)
              Spacer()
              seeAllButton(title, seeAll)
            }
            VStack(alignment: .leading, spacing: 2) {
              Text(title)
                .font(Theme.title)
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
              seeAllButton(title, seeAll)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
          }
        }
      }
      .padding(.horizontal, 16)
      if rows.isEmpty, let empty {
        Text(empty)
          .font(Theme.subtitle)
          .foregroundStyle(Theme.muted)
          .padding(.horizontal, 16)
      } else if !rows.isEmpty {
        ScrollView(.horizontal, showsIndicators: false) {
          LazyHStack(spacing: 12) {
            ForEach(browseOrder(rows)) { recipe in
              BrowseRecipeTile(recipe: recipe)
                .frame(width: typeSize.isAccessibilitySize ? 280 : 160)
            }
          }
          .padding(.horizontal, 16)
        }
      }
    }
  }

  private var filterChips: some View {
    ScrollView(.horizontal, showsIndicators: false) {
      HStack(spacing: 8) {
        chip("All", on: filters.isEmpty) { filters = [] }
        ForEach(RecipeSearchFilter.allCases) { filter in
          chip(filter.label, systemImage: filter == .reviewed ? "checkmark.seal.fill" : nil, on: filters.contains(filter)) {
            if filters.contains(filter) {
              filters.remove(filter)
            } else {
              filters.insert(filter)
            }
            if filter == .hidden {
              Task { hiddenRecipes = await store.loadHiddenRecipes() }
            }
            if filter == .pantry {
              Task {
                if let items = try? await KitchenAPI.pantry() { pantryHave = PantryMatch.have(items) }
              }
            }
          }
        }
      }
      .padding(.horizontal, 16)
    }
  }

  private func chip(_ title: String, systemImage: String? = nil, on: Bool, action: @escaping () -> Void) -> some View {
    Button(action: action) {
      HStack(spacing: 4) {
        if let systemImage { Image(systemName: systemImage) }
        Text(title)
      }
    }
    .font(Theme.chipLabel)
    .padding(.horizontal, 12)
    .padding(.vertical, 7)
    .background(on ? Theme.ink : Theme.chip)
    .foregroundStyle(on ? Theme.surface : Theme.ink)
    .clipShape(Capsule())
    .buttonStyle(.plain)
  }

  @ViewBuilder
  private func recipeGrid(_ rows: [RecipeSummary], empty: String?) -> some View {
    if rows.isEmpty {
      if let empty {
        Text(empty)
          .foregroundStyle(Theme.muted)
          .frame(maxWidth: .infinity, alignment: .leading)
      }
    } else {
      LazyVGrid(columns: recipeColumns(typeSize), spacing: 16) {
        ForEach(rows) { recipe in
          BrowseRecipeTile(recipe: recipe)
        }
      }
    }
  }

  private func browseOrder(_ rows: [RecipeSummary]) -> [RecipeSummary] {
    let seed = UInt64(Calendar.current.ordinality(of: .day, in: .era, for: Date())!)
    func score(_ recipe: RecipeSummary) -> UInt64 {
      var value = UInt64(recipe.id) ^ seed
      value = (value ^ (value >> 16)) &* 0x45d9f3b
      return value ^ (value >> 16)
    }
    return rows.sorted { score($0) < score($1) }
  }

  /// Every list comes from RecipeCollections, the same class (and rules) as on web and Android.
  private var collections: RecipeCollections { RecipeCollections(store.recipes, pantryHave: pantryHave) }
  private var favorites: [RecipeSummary] { collections.favorites }
  private var toTry: [RecipeSummary] { collections.toTry }
  private var popular: [RecipeSummary] { collections.popular }
  private var mine: [RecipeSummary] { collections.mine }
  private var simple: [RecipeSummary] { collections.simple }
  private var sauces: [RecipeSummary] { collections.sauces }
  private var comingSoon: [RecipeSummary] { collections.comingSoon }

  private func rows(for list: RecipeListKind) -> [RecipeSummary] {
    switch list {
    case .suggestions: suggestedIds.compactMap { id in store.recipes.first { $0.id == id } }
    case .fav: favorites
    case .tryLater: toTry
    case .popular: popular
    case .mine: mine
    case .simple: simple
    case .budget: collections.budget
    case .pantry: collections.pantry
    case .sauces: sauces
    case .comingSoon: comingSoon
    case .hidden: hiddenRecipes
    case .all: collections.all
    }
  }

  private var searchRows: [RecipeSummary] {
    var rows = filters.contains(.hidden) ? hiddenRecipes : store.recipes
    let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    if filters.contains(.hidden), !q.isEmpty {
      rows = rows.filter { recipe in
        recipe.name.lowercased().contains(q)
          || recipe.ingredients.contains { $0.lowercased().contains(q) }
      }
    }
    return collections.filter(rows, filters, pantryHave: pantryHave)
  }
}

private struct RecipeGridPage: View {
  let title: String
  let recipes: [RecipeSummary]
  @Environment(\.dynamicTypeSize) private var typeSize

  var body: some View {
    ScrollView {
      if recipes.isEmpty {
        Text(Copy.text("ui.no.recipes"))
          .foregroundStyle(Theme.muted)
          .frame(maxWidth: .infinity, alignment: .leading)
          .padding()
      } else {
        LazyVGrid(columns: recipeColumns(typeSize), spacing: 16) {
          ForEach(recipes) { recipe in
            BrowseRecipeTile(recipe: recipe)
          }
        }
        .padding()
      }
    }
    .background(Theme.bg)
    .navigationTitle(title)
    .largeNavigationTitle()
  }
}

private struct PlanStripSnapshot: Equatable {
  let planID: Int?
  let count: Int
}

/// Small carousel of this week's meals, pinned under the recipe list while browsing (#88).
private struct PlanStrip: View {
  @EnvironmentObject private var store: Store
  @AppStorage("planStripHidden") private var hidden = false
  @ScaledMetric(relativeTo: .caption) private var nameHeight: CGFloat = 32

  private var slots: [PlanSlot] { store.plan?.slots ?? [] }

  var body: some View {
    if !slots.isEmpty {
      if hidden {
        HStack {
          Spacer()
          Button {
            hidden = false
          } label: {
            Label("This week · \(slots.count)", systemImage: "fork.knife")
              .font(Theme.count)
              .foregroundStyle(.white)
              .padding(.horizontal, 14)
              .padding(.vertical, 8)
              .background(Theme.ink, in: Capsule())
          }
          .accessibilityLabel("Show this week's meals, \(slots.count)")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
      } else {
        VStack(alignment: .leading, spacing: 6) {
          HStack {
            Text("This week · \(slots.count)")
              .font(Theme.sectionHeader)
              .foregroundStyle(Theme.ink)
            Spacer()
            Button {
              hidden = true
            } label: {
              Image(systemName: "xmark")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(Theme.muted)
                .frame(width: 44, height: 32)
                .contentShape(Rectangle())
            }
            .accessibilityLabel(Copy.text("ui.hide.this.weeks.meals"))
          }
          .padding(.leading, 16)
          .padding(.trailing, 4)
          ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
              LazyHStack(alignment: .top, spacing: 8) {
                ForEach(slots) { slot in
                  NavigationLink {
                    RecipeDetailView(id: slot.recipeId)
                  } label: {
                    VStack(alignment: .leading, spacing: 3) {
                      RecipePhoto(path: slot.photoPath, fill: true)
                        .opacity(slot.cooked ? 0.5 : 1)
                        .frame(width: 60, height: 60)
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                      Text(slot.recipeName)
                        .font(Theme.recipeCardServing)
                        .foregroundStyle(Theme.ink)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                        .frame(width: 60, alignment: .leading)
                    }
                  }
                  .buttonStyle(.plain)
                  .id(slot.id)
                  .accessibilityLabel("Open \(slot.recipeName)")
                }
              }
              .padding(.horizontal, 16)
            }
            .frame(height: 66 + nameHeight)
            // A different week starts at its first meal; additions reveal the newest meal.
            .onChange(of: PlanStripSnapshot(planID: store.plan?.id, count: slots.count)) { old, new in
              if old.planID != new.planID {
                if let first = slots.first { proxy.scrollTo(first.id, anchor: .leading) }
                return
              }
              guard old.count > 0, new.count > old.count,
                    let last = slots.last else { return }
              withAnimation { proxy.scrollTo(last.id, anchor: .trailing) }
            }
          }
        }
        .padding(.top, 6)
        .background(Theme.surface.opacity(0.5))
        .overlay(alignment: .top) { Theme.line.frame(height: 1) }
      }
    }
  }
}

/// Temporary name until Recipes migrates to shared `RecipeTile` in RecipeTile.swift.
struct BrowseRecipeTile: View {
  @EnvironmentObject private var store: Store
  let recipe: RecipeSummary

  var body: some View {
    if recipe.comingSoon { comingSoonTile } else { readyTile }
  }

  /// Dimmed photo with a "Coming soon" label; no link, no add button.
  private var comingSoonTile: some View {
    VStack(alignment: .leading, spacing: 8) {
      Color.clear
        .aspectRatio(1, contentMode: .fit)
        .overlay {
          RecipePhoto(path: recipe.photoPath, fill: true)
            .grayscale(0.6)
            .opacity(0.6)
        }
        .overlay {
          Text(Copy.text("ui.coming.soon"))
            .font(.footnote.weight(.bold))
            .foregroundStyle(.white)
            .shadow(color: .black.opacity(0.6), radius: 3)
        }
        .clipped()
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
      Text(recipe.name)
        .font(Theme.recipeCardServing)
        .foregroundStyle(Theme.muted)
        .lineLimit(2)
      RecipeStatusLine(minutes: recipe.cookingMinutes, reviewed: recipe.reviewed)
    }
    .accessibilityElement(children: .combine)
    .accessibilityLabel("\(recipe.name), coming soon\(recipe.reviewed ? ", \(Copy.text("recipe.reviewed.description"))" : "")")
  }

  private var readyTile: some View {
    NavigationLink {
      RecipeDetailView(id: recipe.id)
    } label: {
      VStack(alignment: .leading, spacing: 8) {
        Color.clear
          .aspectRatio(1, contentMode: .fit)
          .overlay {
            // fill: size to this square. The old fixed 220pt banner overflowed it,
            // which zoomed the photo in and let the hidden overflow steal taps.
            RecipePhoto(path: recipe.photoPath, fill: true)
              .allowsHitTesting(false)
          }
          .clipped()
          .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
          .overlay(alignment: .topTrailing) {
            Button {
              Task { await store.toggleWeek(recipe) }
            } label: {
              Image(
                systemName: store.onWeek(recipe.id) ? "checkmark.circle.fill" : "plus.circle.fill"
              )
              .scaledIcon(size: 32, width: 44, height: 44)
              .symbolRenderingMode(.palette)
              .foregroundStyle(
                Color.white, store.onWeek(recipe.id) ? Theme.accent : Color.black.opacity(0.35)
              )
              .contentShape(Rectangle())
            }
            .buttonStyle(.borderless)
            .padding(4)
            .accessibilityLabel(
              store.onWeek(recipe.id) ? Copy.text("ui.remove.from.this.plan") : Copy.text("ui.add.to.this.plan"))
          }
          .contentShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        RecipeCardName(name: recipe.name, lineLimit: 2, reservesSpace: true)
        RecipeStatusLine(minutes: recipe.cookingMinutes, reviewed: recipe.reviewed)
      }
    }
    .buttonStyle(.plain)
    .contextMenu {
      Button(recipe.favorited ? "Unfavorite" : "Favorite") {
        Task { await store.toggleFavorite(recipe) }
      }
      Button(store.onWeek(recipe.id) ? Copy.text("ui.remove.from.plan") : Copy.text("ui.add.to.plan")) {
        Task { await store.toggleWeek(recipe) }
      }
      Button(recipe.toTry ? Copy.text("ui.remove.from.to.try") : Copy.text("ui.to.try.2")) {
        Task { await store.toggleTryLater(recipe) }
      }
      Button(
        recipe.hidden ? Copy.text("ui.unhide.recipe") : Copy.text("ui.hide.recipe"),
        role: recipe.hidden ? .none : .destructive
      ) {
        Task { _ = await store.setHidden(id: recipe.id, on: !recipe.hidden) }
      }
    }
  }
}

private enum RecipePageTab: String {
  case overview, cook
}

private struct RecipePhotoOffsetKey: PreferenceKey {
  static var defaultValue: CGFloat = .greatestFiniteMagnitude
  static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
    value = nextValue()
  }
}

struct RecipeDetailView: View {
  let id: Int
  @EnvironmentObject private var store: Store
  @Environment(\.dismiss) private var dismiss
  @State private var recipe: RecipeDetail?
  @State private var error: String?
  private var added: Bool { store.onWeek(id) }
  @State private var adding = false
  @State private var planNotice: String?
  @State private var showingMenu = false
  @State private var tab: RecipePageTab = .overview
  @State private var nameExpanded = false
  @State private var draftServings: Int?
  @State private var reporting = false
  @State private var reportReason: RecipeReportReason?
  @State private var reportNote = ""
  @State private var reportSending = false
  @State private var reported = false
  @State private var collapsed = false

  private var mealServings: Int {
    if let slot = store.plan?.slots.first(where: { $0.recipeId == id }) {
      return slot.servings
    }
    return draftServings ?? store.familyPortions ?? recipe?.servings ?? 4
  }

  var body: some View {
    Group {
      if let recipe {
        ScrollView {
          VStack(alignment: .leading, spacing: 16) {
            RecipeGalleryView(recipe: recipe, canEdit: !recipe.catalog, hero: true) { updated in
              self.recipe = updated
            }
            .background {
              GeometryReader { geo in
                Color.clear.preference(
                  key: RecipePhotoOffsetKey.self,
                  value: geo.frame(in: .named("recipe-scroll")).maxY
                )
              }
            }

            Button {
              nameExpanded.toggle()
            } label: {
              Text(recipe.name)
                .font(Theme.recipeTitle)
                .foregroundStyle(Theme.ink)
                .multilineTextAlignment(.leading)
                .lineLimit(nameExpanded ? nil : 2)
                .truncationMode(.tail)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(recipe.name)
            .accessibilityAddTraits(.isHeader)
            .accessibilityRemoveTraits(.isButton)
            .padding(.horizontal)

            metaRow(recipe).padding(.horizontal)
            pageSwitch.padding(.horizontal)

            if tab == .overview {
              // One shared amount column, as wide as the longest amount (up to 160pt).
              // A fixed one-line width clipped longer amounts and let blank amounts
              // pull the name back to the left edge.
              Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 0) {
                ForEach(Array(recipe.ingredients.enumerated()), id: \.element.id) { i, ing in
                  if i > 0 {
                    GridRow {
                      Rectangle().fill(Theme.line).frame(height: 1).gridCellColumns(2)
                    }
                  }
                  GridRow(alignment: .firstTextBaseline) {
                    Text(scaleAmount(ing.quantity ?? "", from: recipe.servings, to: mealServings))
                      .font(Theme.count.weight(.semibold))
                      .foregroundStyle(Theme.ink)
                      .multilineTextAlignment(.leading)
                      .fixedSize(horizontal: false, vertical: true)
                      .frame(maxWidth: 160, alignment: .leading)
                      .padding(.vertical, 8)
                    Text(ing.name)
                      .frame(maxWidth: .infinity, alignment: .leading)
                      .fixedSize(horizontal: false, vertical: true)
                      .padding(.vertical, 8)
                  }
                }
              }
              .font(Theme.body)
              .padding(.horizontal)
            } else {
              if recipe.instructionsCustomized {
                Text(Copy.text("ui.instructions.customized.by.dinner.desk"))
                  .font(Theme.subtitle).foregroundStyle(Theme.muted)
                  .padding(.horizontal)
              }
              if let link = recipe.sourceLink {
                Link(destination: link) {
                  Text("\(recipe.instructionsSource == "import" ? Copy.text("ui.steps.from") : "Source:") \((link.host() ?? "").replacingOccurrences(of: "www.", with: ""))")
                    .font(Theme.subtitle).foregroundStyle(Theme.accent)
                }
                .padding(.horizontal)
              }
              ForEach(Array(recipe.instructions.enumerated()), id: \.offset) { i, step in
                Text("Step \(i + 1) of \(recipe.instructions.count)")
                  .font(Theme.action).foregroundStyle(Theme.ink)
                  .padding(.horizontal)
                CookStepRow(index: i, step: step).padding(.horizontal)
              }
            }
          }
          .padding(.bottom, 24)
        }
        .coordinateSpace(name: "recipe-scroll")
        .onPreferenceChange(RecipePhotoOffsetKey.self) { maxY in
          collapsed = maxY < 88
        }
        .ignoresSafeArea(edges: .top)
        .background(Theme.bg)
      } else if let error {
        ErrorBanner(message: error).padding()
      } else {
        ProgressView()
      }
    }
    .overlay(alignment: .top) {
      if let recipe { recipeChrome(recipe) }
    }
    .overlay(alignment: .bottom) {
      if let planNotice {
        Text(planNotice)
          .font(Theme.body)
          .padding()
          .background(Theme.bg, in: Capsule())
          .shadow(radius: 4)
          .padding(.bottom, 16)
          .allowsHitTesting(false)
      }
    }
    .task(id: planNotice) {
      guard planNotice != nil else { return }
      do { try await Task.sleep(for: .seconds(2)) } catch { return }
      planNotice = nil
    }
    .navigationBarTitleDisplayMode(.inline)
    .toolbar(.hidden, for: .navigationBar)
    .menuSheet(isPresented: $showingMenu) {
      if let recipe {
        [
          MenuSheetItem(title: recipe.toTry ? Copy.text("ui.remove.from.to.try") : Copy.text("ui.to.try.2"), systemImage: recipe.toTry ? "bookmark.fill" : "bookmark") {
            Task { await tryLater(recipe) }
          },
          MenuSheetItem(title: recipe.hidden ? Copy.text("ui.unhide.recipe") : Copy.text("ui.hide.recipe"), systemImage: recipe.hidden ? "eye" : "eye.slash", destructive: !recipe.hidden) {
            Task { await hide(on: !recipe.hidden) }
          }
        ] + (recipe.catalog ? [
          MenuSheetItem(title: reported ? "Reported. Thanks" : Copy.text("ui.report.a.problem"), systemImage: "flag") {
            guard !reported else { return }
            reportReason = nil
            reportNote = ""
            // Let the menu finish closing before the report sheet opens.
            Task { try? await Task.sleep(for: .milliseconds(350)); reporting = true }
          }
        ] : [])
      } else { [] }
    }
    .sheet(isPresented: $reporting) { reportSheet }
    .task {
      // Show the saved recipe at once; ask the server only when there is none or it's old.
      let key = ResponseCache.key("recipes/\(id)")
      if recipe == nil, let saved: RecipeDetail = API.cached("recipes/\(id)") { recipe = saved }
      let listed = store.recipes.first { $0.id == id }?.reviewed
      if let listed, var shown = recipe, shown.reviewed != listed {
        shown.reviewed = listed
        recipe = shown
      }
      let age = ResponseCache.age(of: key) ?? .infinity
      if recipe == nil || age > Freshness.recipeAge || listed != recipe?.reviewed {
        do {
          recipe = try await API.get("recipes/\(id)", cache: true)
        } catch {
          // With a saved copy on screen (e.g. no signal in the store), keep showing it.
          if recipe == nil { self.error = error.localizedDescription }
        }
      }
      await store.loadGroceryPrefs(onlyIfStale: true)
    }
  }

  /// Why the recipe is wrong, in the user's words. The server keeps it with the recipe as they saw it.
  private var reportSheet: some View {
    NavigationStack {
      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          Text("What's wrong?").font(Theme.action).foregroundStyle(Theme.ink)
          ForEach(RecipeReportReason.allCases) { reason in
            Button { reportReason = reason } label: {
              HStack(spacing: 10) {
                Image(systemName: reportReason == reason ? "largecircle.fill.circle" : "circle")
                  .foregroundStyle(reportReason == reason ? Theme.accent : Theme.muted)
                Text(reason.label).font(Theme.body).foregroundStyle(Theme.ink)
                Spacer()
              }
              .frame(minHeight: 44)
              .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityAddTraits(reportReason == reason ? .isSelected : [])
          }
          Text(Copy.text("ui.anything.to.add.optional")).font(Theme.action).foregroundStyle(Theme.ink)
          TextField("e.g. Step 4 says to add the cream but it's not in the ingredients", text: $reportNote, axis: .vertical)
            .accessibilityLabel("Recipe report details (optional)")
            .font(Theme.subtitle)
            .lineLimit(3...8)
            .padding(12)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.line))
          Button {
            guard let reason = reportReason else { return }
            reportSending = true
            Task {
              let sent = await store.reportRecipe(id, reason: reason.rawValue,
                                                  note: reportNote.trimmingCharacters(in: .whitespacesAndNewlines))
              reportSending = false
              if sent { reported = true; reporting = false; planNotice = Copy.text("ui.thanks.well.take.a.look") }
            }
          } label: {
            Text(reportSending ? "Sending…" : Copy.text("ui.send.report")).font(Theme.action).foregroundStyle(Theme.bg)
              .frame(maxWidth: .infinity, minHeight: 50)
              .background(reportReason == nil ? Theme.muted : Theme.ink, in: RoundedRectangle(cornerRadius: 14))
          }
          .buttonStyle(.plain)
          .disabled(reportReason == nil || reportSending)
        }
        .padding()
      }
      .background(Theme.bg)
      .navigationTitle(Copy.text("ui.report.a.problem")).navigationBarTitleDisplayMode(.inline)
      .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { reporting = false } } }
    }
  }

  private func recipeChrome(_ recipe: RecipeDetail) -> some View {
    HStack(spacing: 8) {
      Button { dismiss() } label: {
        Image(systemName: "chevron.left")
          .font(.body.weight(.semibold))
          .foregroundStyle(Theme.ink)
          .frame(width: 44, height: 44)
          .background(Theme.surface, in: Circle())
          .shadow(color: .black.opacity(0.12), radius: 8, y: 2)
      }
      .buttonStyle(.plain)
      .accessibilityLabel("Back")
      if collapsed {
        if let path = recipe.photos.first?.path {
          RecipePhoto(path: path)
            .frame(width: 32, height: 32)
            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
        }
        Text(recipe.name)
          .font(.custom("Fraunces72pt-SemiBold", size: 17, relativeTo: .headline))
          .foregroundStyle(Theme.ink)
          .lineLimit(1)
      }
      Spacer(minLength: 0)
      HStack(spacing: 4) {
        Button { Task { await addToWeek() } } label: {
          Image(systemName: added ? "minus.circle.fill" : "plus.circle")
            .font(.title3)
            .foregroundStyle(Theme.accent)
            .frame(width: 44, height: 44)
        }
        .buttonStyle(.plain)
        .disabled(adding)
        .accessibilityLabel(added ? "Remove from this week" : "Add to this week")
        Button { Task { await favorite(recipe) } } label: {
          Image(systemName: recipe.favorited ? "heart.fill" : "heart")
            .font(.title3)
            .foregroundStyle(Theme.accent)
            .frame(width: 44, height: 44)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(recipe.favorited ? "Remove from favorites" : "Add to favorites")
        Button { showingMenu = true } label: {
          Image(systemName: "ellipsis")
            .font(.title3.weight(.bold))
            .foregroundStyle(Theme.accent)
            .frame(width: 44, height: 44)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Copy.text("ui.recipe.options"))
      }
      .padding(.horizontal, 4)
      .background(Theme.surface, in: Capsule())
      .shadow(color: .black.opacity(0.12), radius: 8, y: 2)
    }
    .padding(.horizontal, 16)
    .padding(.top, 8)
    .padding(.bottom, collapsed ? 8 : 0)
    .background(collapsed ? Theme.bg : Color.clear)
    .overlay(alignment: .bottom) {
      if collapsed { Rectangle().fill(Theme.line).frame(height: 1) }
    }
  }

  private func metaRow(_ recipe: RecipeDetail) -> some View {
    HStack(spacing: 12) {
      if recipe.cookingMinutes != nil {
        HStack(spacing: 4) {
          Image(systemName: "clock").font(.caption).foregroundStyle(Theme.muted)
          cookTime(recipe).foregroundStyle(Theme.ink)
        }
      }
      servingAdjuster
      Spacer(minLength: 8)
      if recipe.reviewed {
        ReviewedBadge(detail: true)
          .fixedSize()
          .layoutPriority(1)
      }
    }
  }

  private var pageSwitch: some View {
    HStack(spacing: 8) {
      pageButton("Ingredients", systemImage: "list.bullet", tab: .overview)
      pageButton("Start cooking", systemImage: "play.fill", tab: .cook)
    }
  }

  private func pageButton(_ title: String, systemImage: String, tab: RecipePageTab) -> some View {
    let on = self.tab == tab
    return Button { self.tab = tab } label: {
      Label(title, systemImage: systemImage)
        .font(Theme.action)
        .foregroundStyle(on ? Theme.surface : Theme.ink)
        .frame(maxWidth: .infinity, minHeight: 48)
        .background(on ? Theme.ink : Theme.surface, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay {
          if !on {
            RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Theme.line, lineWidth: 1)
          }
        }
    }
    .buttonStyle(.plain)
    .accessibilityAddTraits(on ? .isSelected : [])
  }

  private var servingAdjuster: some View {
    HStack(spacing: 8) {
      Button {
        Task { await bumpServings(-1) }
      } label: {
        Image(systemName: "minus.circle").foregroundStyle(Theme.accent)
          .frame(minWidth: 44, minHeight: 44)
          .contentShape(Rectangle())
      }
      .disabled(mealServings <= 1)
      .accessibilityLabel(Copy.text("ui.fewer.servings"))
      HStack(spacing: 4) {
        Image(systemName: "person.2").font(.caption).foregroundStyle(Theme.muted)
        Text("\(mealServings)")
          .foregroundStyle(Theme.ink)
          .lineLimit(1)
      }
      .accessibilityElement(children: .ignore)
      .accessibilityLabel("\(mealServings) servings")
      Button {
        Task { await bumpServings(1) }
      } label: {
        Image(systemName: "plus.circle").foregroundStyle(Theme.accent)
          .frame(minWidth: 44, minHeight: 44)
          .contentShape(Rectangle())
      }
      .disabled(mealServings >= 50)
      .accessibilityLabel(Copy.text("ui.more.servings"))
    }
    .buttonStyle(.borderless)
  }

  @ViewBuilder
  private func cookTime(_ recipe: RecipeDetail) -> some View {
    if let mins = recipe.cookingMinutes {
      Text("\(mins) min")
        .foregroundStyle(Theme.muted)
        .lineLimit(1)
        .fixedSize(horizontal: true, vertical: false)
    }
  }

  private func bumpServings(_ delta: Int) async {
    let next = min(50, max(1, mealServings + delta))
    if next == mealServings { return }
    if store.onWeek(id) {
      await store.setServingsForRecipe(id, next)
    } else {
      draftServings = next
    }
  }

  private func favorite(_ current: RecipeDetail) async {
    if let next = await store.setFavorite(id: current.id, on: !current.favorited) {
      recipe = next
    }
  }

  private func tryLater(_ current: RecipeDetail) async {
    if let next = await store.setTryLater(id: current.id, on: !current.toTry) {
      recipe = next
    }
  }

  private func hide(on: Bool) async {
    if let next = await store.setHidden(id: id, on: on) {
      recipe = next
      if on { dismiss() }
    }
  }

  private func addToWeek() async {
    guard !adding else { return }
    let removing = added
    error = nil
    planNotice = nil
    adding = true
    defer { adding = false }
    if removing { await store.removeFromWeek(recipeId: id) }
    else { await store.addToWeek(recipeId: id, servings: draftServings) }
    if added != removing {
      planNotice = removing ? Copy.text("ui.removed.from.this.plan") : Copy.text("ui.added.to.this.plan")
    } else { error = store.error }
  }
}

private struct CookStepRow: View {
  let index: Int
  let step: InstructionStep

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(alignment: .center, spacing: 8) {
        Text("\(index + 1).").foregroundStyle(Theme.accent)
      }
      stepBody
        .frame(maxWidth: .infinity, alignment: .leading)
      // Far-future feature: keep duration parsing/countdowns out of Cook rendering.
      // StepTimers(text: step.displayText)
      if let ings = step.ings, !ings.isEmpty {
        VStack(alignment: .leading, spacing: 2) {
          ForEach(amountLines(ings), id: \.self) { line in
            Text(line).font(Theme.subtitle).foregroundStyle(Theme.muted)
          }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
      }
    }
    .padding(.bottom, 8)
  }

  @ViewBuilder
  private var stepBody: some View {
    let text = step.displayText
    let lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
    if let first = lines.first, first.hasSuffix(":"), first.count <= 70 {
      Text(first).font(Theme.action)
      if lines.count > 1 {
        Text(lines.dropFirst().joined(separator: "\n"))
      }
    } else {
      Text(text)
    }
  }

  private func amountLines(_ text: String) -> [String] {
    text
      .replacingOccurrences(of: "\r\n", with: "\n")
      .split(separator: "\n")
      .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
      .filter { !$0.isEmpty }
      .map { line in
        if line.hasPrefix("- ") || line.hasPrefix("• ") { return line }
        return "· \(line)"
      }
  }
}

/// The primary photo opens first; the rest can be swiped without leaving the recipe.
private struct RecipeGalleryView: View {
  let recipe: RecipeDetail
  let canEdit: Bool
  var hero = false
  let onChange: (RecipeDetail) -> Void
  @EnvironmentObject private var store: Store
  @State private var selected = ""
  @State private var picked: [PhotosPickerItem] = []
  @State private var busy = false
  @State private var notice: String?
  @State private var error: String?
  @State private var confirmDelete = false
  @State private var showingAI = false

  private var current: RecipeGalleryPhoto? {
    recipe.photos.first(where: { $0.path == selected }) ?? recipe.photos.first
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      if recipe.photos.isEmpty && hero {
        Color.clear.frame(height: 120)
      }
      if !recipe.photos.isEmpty {
        Color.clear.aspectRatio(1, contentMode: .fit)
          .overlay {
            TabView(selection: $selected) {
              ForEach(recipe.photos) { photo in
                RecipePhoto(path: photo.path, large: true)
                  .overlay(alignment: .bottomTrailing) {
                    if !hero { RecipePhotoCredit(photo: photo) }
                  }
                  .tag(photo.path)
              }
            }
            .tabViewStyle(.page(indexDisplayMode: recipe.photos.count > 1 ? .always : .never))
            .indexViewStyle(.page(backgroundDisplayMode: .always))
          }
          .clipShape(hero ? AnyShape(Rectangle()) : AnyShape(RoundedRectangle(cornerRadius: 16, style: .continuous)))
          .overlay(alignment: .top) {
            if hero {
              LinearGradient(colors: [.black.opacity(0.28), .clear], startPoint: .top, endPoint: .bottom)
                .frame(height: 88)
                .allowsHitTesting(false)
            }
          }
          .overlay(alignment: .bottomLeading) {
            if hero, current?.ai == true { aiPhotoPill }
          }
          .overlay(alignment: .bottomTrailing) {
            if hero, let current { RecipePhotoCredit(photo: current).padding(8) }
          }
          .accessibilityLabel(Copy.text("ui.recipe.photos"))
        if !hero {
        HStack {
          if recipe.photos.count > 1 {
            Button { move(-1) } label: { Image(systemName: "chevron.left").frame(minWidth: 44, minHeight: 44) }
              .disabled(current?.path == recipe.photos.first?.path)
              .accessibilityLabel(Copy.text("ui.previous.photo"))
          }
          if let current, let index = recipe.photos.firstIndex(where: { $0.path == current.path }) {
            Text("\(index + 1) / \(recipe.photos.count)\(current.primary ? " · Primary" : "")")
              .font(Theme.subtitle)
              .accessibilityAddTraits(.updatesFrequently)
          }
          if recipe.photos.count > 1 {
            Button { move(1) } label: { Image(systemName: "chevron.right").frame(minWidth: 44, minHeight: 44) }
              .disabled(current?.path == recipe.photos.last?.path)
              .accessibilityLabel(Copy.text("ui.next.photo"))
          }
        }
        .frame(maxWidth: .infinity)
        if current?.ai == true {
          StarTip(id: "recipes.ai-photo")
        } else if current?.shared == true {
          StarTip(id: "recipes.shared-photo")
        }
        }
      }
      if canEdit {
        Group {
        ViewThatFits(in: .horizontal) {
          HStack { photoActions }
          VStack(alignment: .leading) { photoActions }
        }
        .disabled(busy)
        Text(recipe.catalog
          ? "Add your own photos. The primary photo appears on recipe cards. Delete photo removes the one showing now. Catalog photo changes, including deletes, are shared with everyone."
          : "Add your own photos. The primary photo appears on recipe cards. Delete photo removes the one showing now.")
          .font(Theme.subtitle).foregroundStyle(Theme.muted)
        }
        .padding(.horizontal, hero ? 16 : 0)
      }
      if busy { ProgressView(notice ?? "Saving photos…") }
      else if let notice { Text(notice).font(Theme.subtitle) }
      if let error { Text(error).foregroundStyle(.red).accessibilityLabel(error) }
    }
    .confirmationDialog(
      recipe.catalog ? "Delete this photo for everyone?" : "Delete this photo?",
      isPresented: $confirmDelete,
      titleVisibility: .visible
    ) {
      Button(Copy.text("ui.delete.photo"), role: .destructive) { Task { await deleteCurrent() } }
      Button("Cancel", role: .cancel) {}
    }
    .onAppear { selected = recipe.photos.first?.path ?? "" }
    .onChange(of: recipe.photoPath) { _, _ in selected = recipe.photos.first?.path ?? "" }
    .onChange(of: picked) { _, items in
      guard !items.isEmpty else { return }
      Task { await upload(items) }
    }
  }

  private var aiPhotoPill: some View {
    Button { showingAI = true } label: {
      Label("AI photo", systemImage: "sparkle")
        .font(.caption.weight(.semibold))
        .foregroundStyle(Theme.ink)
        .lineLimit(1)
        .fixedSize()
        .padding(.horizontal, 12)
        .frame(minHeight: 44)
        .background(Theme.surface, in: Capsule())
    }
    .buttonStyle(.plain)
    .padding(12)
    .accessibilityLabel("AI photo")
    .popover(isPresented: $showingAI) {
      Text(Copy.text("recipes.ai-photo"))
        .font(Theme.subtitle)
        .padding()
        .presentationCompactAdaptation(.popover)
    }
  }

  @ViewBuilder private var photoActions: some View {
    PhotosPicker(selection: $picked, matching: .images) {
      Label(Copy.text("ui.add.photos"), systemImage: "photo.badge.plus")
        .frame(minHeight: 44)
    }
    if let current, !current.primary {
      Button(Copy.text("ui.make.primary")) { Task { await makePrimary(current.path) } }
        .frame(minHeight: 44)
    }
    if current != nil {
      Button(Copy.text("ui.delete.photo"), role: .destructive) { confirmDelete = true }
        .frame(minHeight: 44)
    }
  }

  private func move(_ delta: Int) {
    guard let current, let index = recipe.photos.firstIndex(where: { $0.path == current.path }) else { return }
    let next = index + delta
    guard recipe.photos.indices.contains(next) else { return }
    withAnimation { selected = recipe.photos[next].path }
  }

  private func upload(_ items: [PhotosPickerItem]) async {
    busy = true
    error = nil
    var saved = 0
    defer { busy = false; picked = [] }
    do {
      for item in items {
        notice = "Adding photo \(saved + 1) of \(items.count)…"
        guard let raw = try await item.loadTransferable(type: Data.self),
              let image = UIImage(data: raw), let data = RecipeFormView.photoData(image) else {
          throw GalleryError.unreadable
        }
        let next: RecipeDetail = try await API.send("recipes/\(recipe.id)/photos", method: "POST",
          body: ["photo_data": data], cacheAs: "recipes/\(recipe.id)")
        onChange(next)
        saved += 1
      }
      notice = "\(saved) \(saved == 1 ? "photo added" : "photos added")."
    } catch {
      notice = saved > 0 ? "\(saved) \(saved == 1 ? "photo was" : "photos were") added." : nil
      self.error = "\(error.localizedDescription) Select the remaining photos to try again."
    }
    if saved > 0 { await store.loadAll() }
  }

  private func deleteCurrent() async {
    guard let current else { return }
    busy = true
    error = nil
    defer { busy = false }
    do {
      let next: RecipeDetail = try await API.send("recipes/\(recipe.id)/photos", method: "DELETE",
        body: ["path": current.path], cacheAs: "recipes/\(recipe.id)")
      onChange(next)
      selected = next.photos.first?.path ?? ""
      notice = Copy.text("ui.photo.deleted")
      await store.loadAll()
    } catch { self.error = error.localizedDescription }
  }

  private func makePrimary(_ path: String) async {
    busy = true
    error = nil
    defer { busy = false }
    do {
      let next: RecipeDetail = try await API.send("recipes/\(recipe.id)/photos/primary", method: "PUT",
        body: ["path": path], cacheAs: "recipes/\(recipe.id)")
      onChange(next)
      notice = Copy.text("ui.primary.photo.saved")
      await store.loadAll()
    } catch { self.error = error.localizedDescription }
  }

  private enum GalleryError: LocalizedError {
    case unreadable
    var errorDescription: String? { "Couldn't read this photo. Choose another image." }
  }
}


private struct RecipePhotoCredit: View {
  let photo: RecipeGalleryPhoto
  @State private var showing = false

  var body: some View {
    Button { showing.toggle() } label: {
      Image(systemName: "info.circle")
        .font(.system(size: 13))
        .foregroundStyle(Theme.ink)
        .padding(5)
        .background(.regularMaterial, in: Circle())
        .frame(width: 44, height: 44)
        .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .accessibilityLabel(Copy.text("ui.photo.source"))
    .help(photo.credit ?? Copy.text("ui.photo.source.not.recorded"))
    .popover(isPresented: $showing) {
      VStack(alignment: .leading, spacing: 8) {
        Text(photo.credit ?? Copy.text("ui.photo.source.not.recorded"))
        if let raw = photo.sourceUrl, let url = URL(string: raw),
           ["http", "https"].contains(url.scheme?.lowercased() ?? "") {
          Link(Copy.text("ui.view.source"), destination: url)
        }
      }
      .font(.footnote)
      .padding()
      .presentationCompactAdaptation(.popover)
    }
  }
}
