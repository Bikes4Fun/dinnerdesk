# Dinnerdesk design

What the app does and how it's built. This file describes how things work; it has no
checkboxes. Work still to do, ideas, and open questions live on GitHub issues. [`TODO.md`](TODO.md) lists which issue covers which area.

- **Features** are in the same order as [`TESTER_CHECKLIST.md`](TESTER_CHECKLIST.md). When a rule
  here changes, update the matching tester step in the same commit.
- **Must** = required behavior. **Must not** = things it should never do. **Bug if** = what
  to look for when checking it.

**Position:** a meal planner first: it tells you what to eat next, then builds the grocery
list and prep. Nutrition may come later. It is not a food diary.

---

## Catalog vs this kitchen

**Catalog** is our recipe library. **This kitchen** is one household's plan, grocery list,
pantry, favorites, hides, filters, and any edits on top of catalog recipes.

- A cook tapping Save never writes the catalog. An in-place edit is a kitchen *overlay* on the
  same recipe id. Restore deletes the overlay and the catalog text comes back.
- Copy makes a new kitchen-owned recipe (`parent_recipe_id` = the catalog id) and leaves the
  original alone.
- The operator changes the catalog by publishing (editing seed/JSON and importing, or an explicit
  catalog write that isn't the normal Save button). Publishing changes what Restore returns. It
  must not wipe a kitchen's overlay.

**Bug if:** kitchen Save changes a `recipes` row where `household_id` is null, or a favorite,
hide, plan, pantry, or grocery action creates a new catalog recipe.

---

## Features

### 1. Accounts and Quick start

Email-and-password accounts with a session cookie. All normal features work signed out in a
private kitchen identified by a random guest cookie. Expired sign-in sessions fall back to guest
access. Creating an account keeps the guest kitchen and revokes its anonymous access. Forgot password works on the website and in the iOS app.

The Quick start tour is optional. Its order (chosen on #24, the same on iPhone, Android and web):
Welcome, **How we use AI**, a short what-to-eat survey (diet, avoids, cook time, the same filters
as Settings; saved when you leave it, so a later Skip keeps them), then one card each for
Suggestions, Review and approve, Grocery, Weekend prep, Recipes and ★ tips, and Taste Lab. The
last card offers **Start planning** or **Try Taste Lab**. The tour must not promise that tips fade
until that is built. How we use AI explains that real recipes were developed by people and
shared publicly by reliable sources. AI supplies representative photos and rewritten wording;
the team reviews these and is working through cooking the recipes, checking ingredients and
steps, and taking real photos. The tour descriptions on web, iPhone and Android read the same
keys in `ios/dinnerdesk/copy.json`.

- **Must:** offer Quick start or Skip on first visit; never block the app; replay from
  Settings and More. Offer it once more to everyone after a major update: raise
  `TourView.version` (iPhone) and `TOUR_VERSION` (web/src/Tour.jsx) together. Finishing or
  skipping saves `tour_version` in household prefs. On web, a major update shows a one-line
  What's new notice at the top of the page (Dismiss saves `tour_version`), not the tour popup. On iPhone it also opens once on each new
  build (CFBundleVersion changes, e.g. every TestFlight upload), per device, as What's new.
- **Must (iPhone TestFlight):** before the tour, show once per device, and again after creating
  an account, how to send a screenshot to the developer (Share Beta Feedback). Skipping the
  tour doesn't skip it; More can show it again.
- **Must not:** force the survey before browsing; bury Skip.
- **Bug if:** skipping brings the tour back on the next visit, or saving filters writes a
  catalog recipe.

### 2. Taste Lab

A short session that teaches the app what this household likes. Separate **Swipe meals**
and **Suggest plans** choices let cooks use either activity independently on iPhone and web.
Swiping skips the guided quiz/plan sequence and ends after its meal batch; reviewing plans
does not require swiping first. Filters remain editable in either activity. Both activities
are offered as optional next steps after a session. **Done for now** ends a swipe session early.

A household that has already swiped sees “Pick up where you left off,” with liked and passed
counts. A pass is not suggested again. **Swipe history** (beside Edit filters) lists those
votes and can change a like to a pass, or the reverse. The change is saved and used for
later suggestions.

![Taste Lab home after some swipes](images/taste-lab.jpg)

![Swipe card: pass or like, with Edit filters, Swipe history, and Done for now](images/taste-lab-swipe.jpg)

The Taste Lab introduction separates its photo mosaic, heading, summary, activity buttons,
and privacy note with generous vertical spacing. These intro rules do not change swipe
cards or suggested-plan sizing. Small screens and larger text can scroll.

- **Must:** "Not for us" shows another plan, not a dead end. Swapping a meal in a sample plan
  offers choices, with **More options**. "None" clears allergies or avoids. When nothing is left,
  say so clearly and suggest what to change.
- **Must:** answers are saved to the signed-in account and used for suggestions. Only this
  household's answers count; another household's swipes are never used. Swipe history can
  change a saved like to a pass, or the reverse, and suggestions follow the new vote.
- **Bug if:** a meal outside the filters appears, or the decision buttons cover meal names.

### 3. Suggested meal plans

**New meal plan** (the empty Plan, Grocery, or Prep screen, and the button under the meals on
Plan; not in Plan → ⋯) opens a
**proposal** to review. The live plan stays as it is until that proposal is approved.

- **Must:** the current plan and grocery list stay unchanged until the proposal is approved.
  Approving makes it the plan and rebuilds groceries. Declining keeps the current plan and offers
  another proposal.
- **Must:** review keeps headings and controls compact; explanatory suggestion text is
  omitted from the visible review (updated October 9).
- **Must:** review uses the app's own plain style, not Taste Lab's bordered cards: a rounded
  square photo with a white swap button in its corner, then the name and cook
  time. Approve plan (filled) and Suggest another (outlined) are equal full-width buttons, with
  Improve suggestions centered below.
- **Must:** swap any suggested meal from a picker with search. Choices respect the filters and
  exclude meals already on the proposal. Cancelling the picker changes nothing and records no
  dislike.
- **Must:** the picker opens on the next 8 ranked meals, saved with the proposal when it was
  ranked; Swap and a bigger plan take the next of those. None of them rank again; a search
  looks through the household's pool.
- **Must:** Taste Lab shows the same household pool as suggestions, so its diets, allergies,
  avoids and hidden meals apply there in exactly the same way.
- **Must:** **Fill in this plan** keeps meals already on the week, marked "Your selection",
  and they can't be swapped. Only the open slots are suggested. On iPhone it is in ⋯; on the
  website it is a link on the plan when that plan already has meals. The live plan stays until
  the proposal is approved.
- **Must:** a proposal closed without a decision can be reopened later, including after
  restarting the app.
- **Must:** a reopened proposal is ranked from the household's current filters, pantry, Taste
  Lab, thumbs, and the current ranking code. If anything it was ranked from changed, its
  suggested meals are re-ranked before it is shown. Meals from the week stay, and so do swaps
  that still keep the diets and allergies. Changes start that re-rank in the background, so an
  unchanged or already re-ranked proposal opens as fast as a saved one.
- **Bug if:** a reopened proposal shows meals ranked before a filter, taste, or ranking change.
- **Bug if:** a proposal replaces the plan before approval, or a 👎 meal is suggested.

**How meals are ranked** (strongest signal first; weights live in `app/domain/suggest.py`):

1. Hearted and marked cooked.
2. Marked To try.
3. A thumbs-up (Taste Lab or the plan), or a heart on a meal not yet cooked.
4. Part of a Taste Lab plan the household approved.

A pass or 👎 drops the meal. One to three liked meals can pull in others with similar
ingredients; To try meals pull in similar meals the same way.

A plan is mostly new ideas, not the same few meals they liked. At most 40% of it (1 of 1–2
meals, 2 of 3–5) is meals the household already knows: liked, hearted, cooked, approved or To
try. The rest are new to them, ranked by how close they are to what they liked and by pantry and
grocery reuse. Familiar meals fill in only when too few new meals fit. A meal in the last three
suggested plans ranks lower each time it was in one, so liked meals take turns instead of
showing up in every plan.

Declining a whole plan doesn't lower its meals: they sit out the next three suggested plans (or
come back sooner as a backup when nothing else fits). Swapping a meal out does lower it. Diet
and avoid filters are hard rules (see 5).

- **Bug if:** more than 40% of a suggested plan is meals the household already knows while
  new meals fit.
- **Bug if:** a meal from a declined plan is in one of the next three suggested plans while
  other meals fit.

### 4. Your plan (This week)

This week's meals, scheduled on days or unscheduled. Grocery and prep follow this plan.
The Plan tab badge counts meals that are not cooked yet.

An empty plan centers “Nothing on this plan,” **New meal plan**, and **Add meals** (Recipes).
List rows show a square photo, the name, servings, and Schedule. **Grid View** in ⋯ is two
columns; the same item switches back to List View. Accessibility text sizes stay on the list.
⋯ also offers Fill in this plan, Edit plan (Finish editing while editing), Save as draft, and
Saved plans & history. There is no Mark all cooked: Edit → Select all → Mark cooked covers it.
New meal plan is not in ⋯ either: it is the button under the meals, beside Add meals (iPhone,
Android) or Fill in this plan (website), and on the empty plan. While editing, **Done** sits in the header beside ⋯.

![Empty week](images/plan-empty.png)

![List of this week's meals](images/plan-list.jpg)

![Grid view, with Add meals](images/plan-grid.jpg)

![Plan menu](images/plan-menu.png)

Family portions is the default serving count for recipes being browsed and meals newly
added or suggested. An explicit serving choice overrides it; meals already on the plan
keep their saved servings. Scaling uses the recipe's original yield, which is not rewritten
by this preference. Without a valid saved preference, use the recipe's own yield.

- **Must:** add, move, remove, or change servings on one meal without rebuilding the week.
  The slot keeps the same recipe id (this kitchen's overlay, if any).
- **Must:** unscheduled meals count toward groceries. Marking a meal cooked keeps it on the plan,
  faded, and moving it to another day keeps it cooked.
- **Must:** Edit mode handles servings, scheduling, selecting several meals (mark cooked or
  remove), and 👍/👎 per meal. When every selected meal is already cooked, Mark cooked reads
  **Mark uncooked** and undoes it. The selection stays after either, so the label flips as
  confirmation. 👍/👎 are hidden outside Edit mode. 👎 means never suggested again.
  iPhone selection sits on the right rather than occupying a column beside every photo.
  Schedule and voting share one row when they fit; servings use the next row. Narrow layouts
  and larger text stack controls, while vote explanations remain below the controls.
- **Must:** While editing, a visible **Done** sits in the plan header beside ⋯ (iPhone and
  website). Done leaves Edit mode and clears the selection; ⋯ → Finish editing does the same.
- **Must:** save the plan as a draft without replacing it. Starting a new plan moves the live
  week to history; nothing is deleted. Saved plans can be deleted, except the active plan.
  Plan history lists only plans that were used: past weeks and the approved current plan.
  Declined and pending suggestions are left out.
  Each saved row shows its name (or "Week of …"), dates, meal count, status, first meals and
  when it was saved; delete is a visible button, not swipe-only.
- **Must not:** clone a catalog recipe because it was added to a day; blow away the rest of the
  week to change one day; mix last week's meals into this one.
- **Bug if:** removing a meal leaves its ingredients on the grocery list; moving a meal drops
  cooked; two slots of the same recipe show as two grocery lines.

### 5. Recipes

**Browse.** Always its own tab; never locked behind starting a plan. Rows (Suggestions,
favorites, To try, popular, and so on) are a daily shuffle; the full All recipes list is A–Z.
Hearts, To try, and hides belong to this kitchen.

- **Must:** search the name this kitchen sees (its renamed title, if any). Heart and To try never
  copy the recipe. Hide removes a recipe from browse, search, and suggestions; a hidden recipe
  already on the plan stays there. Add to plan keeps you on the recipe.
- **Must:** "Uses pantry" keeps recipes with two or more ingredients you have (or one that's at
  least 40% of a short list). Never-shop staples don't count. Same rule on iOS and the web.
- **Bug if:** heart, hide, or To try creates a copy; hide removes the recipe for everyone.

**Diet, allergy, and avoid filters** (Settings → Filters, the tour, and Taste Lab).

- **Must:** one filter system. All three screens read and write the household's
  `prefs.filters` (diets, allergens, avoids, time); each sends only the keys it shows and the
  server merges, so the tour can't wipe allergies. Taste Lab's old per-person filters were folded
  into the household's once and no longer apply on their own. Lists live in
  `app/domain/diet_filter.py`; a test keeps the web, iOS, and Taste Lab copies equal.
- **Must:** pick one of omnivore, pescatarian, vegetarian, or vegan; gluten-free and dairy-free
  add on. Allergies: soy, peanut, tree nuts, dairy, egg, gluten, sesame, fish, shellfish, poultry, red meat, Other,
  or None. Avoids: Taste Lab's full list plus spicy, Other, or None.
- **Must:** diets and avoids hide recipes in Recipes *and* in suggestions, matching the name and
  ingredients (including this kitchen's edits). Plant-based items such as peanut butter, coconut
  milk, or "vegan sausage" don't count as dairy or meat. Recipes this kitchen wrote always show.
  Cook time only steers suggestions.
- **Bug if:** a vegan kitchen sees meat, fish, eggs, or dairy in Recipes, or a filter set in Taste
  Lab doesn't show in Settings (or the other way round).

Food search in Other allergies/avoids and grocery substitutions tolerates one misspelled
letter, missing/extra letter, or adjacent letter swap in words of at least four letters
(#85). Literal matches rank ahead of typo matches. Other-food searches still require every
query word to match a known food. Catalog and recipe ingredient choices share the grocery catalog’s plural/alias normalization,
so “red bell pepper” and “red bell peppers” appear once while different colors stay separate.
Selecting a result remains explicit; dietary exclusion
rules do not use fuzzy matching.

**Recipe page and Cook mode.** Overview is the photo and full ingredient list; Cook is numbered
steps. Both show this kitchen's overlay when there is one.

**Recipe photos:** iOS and web Overview open on the primary photo. Swipe horizontally or
use Previous/Next to browse the gallery. **Add photos** accepts multiple images and saves
each immediately; **Make primary** selects the photo used on cards and plans. Adding photos
keeps the current primary (the first upload becomes primary when none exists). Existing
single-photo recipes and older clients keep working. Replacing a photo in the older editor
preserves the previous one in the gallery. Copies retain the gallery and can choose their own
primary. Gallery editing follows recipe permissions: a kitchen's own recipes or catalog
recipes for admins. Catalog edits apply to everyone. AI/shared-photo attribution follows
the photo being viewed. A small ⓘ shows recorded photo credits on hover/focus (web) or
tap (iOS), with a source link when recorded. Credits come from each entry's `credit` and
`source_url` in the catalog's `recipe_photos.json`. A catalog recipe's gallery shows every
entry listed for its archive id, so it can have several different photos. Entries marked
`"developer_tested": true` (photos the developer took of the recipe as cooked) show a gold ★
“Developer tested” badge on the photo. Unknown credits say “Photo source not recorded”;
the recipe source is never assumed to be the photo source. Gallery paths and credits are
included in household data exports.

The Developer tested label is an overlay, never written onto the image. Exact duplicate
gallery images (including copies with different filenames or embedded metadata) share one
display entry and retain tested/AI/shared attribution. The primary path is kept; source
files are unchanged. Deleting that gallery entry removes its duplicate references too,
so the same photo cannot immediately return under another filename.

Admins can independently mark a visible recipe Kitchen-tested on its detail page
on web, iPhone and Android. A checked badge appears on recipe cards, rows and detail pages;
Recipes search offers a Kitchen-tested filter that combines with other filters. Web admins can
also toggle it directly on recipe thumbnails beside the plan and favorite controls.
An admin-only Follow-up toggle sits beside Review and adds or removes the recipe from the
Follow-up queue. Its saved state is included only in admin recipe-list responses.
This changes recipe approval only, without uploading or changing any photos. On web it also
overlays the main photo and regular-user thumbnails, independently of whether a photo is
Developer tested. Both overlays can appear together. Approval does not claim that the recipe
was cooked. Photo credits and the
Developer tested photo badge are unchanged. Only the admin review endpoint may change this
status; ordinary recipe tags cannot award it. Copies start unreviewed. Catalog review changes
are pulled into recipe files by sync and preserved across imports until the file agrees.

Web admins manage recipes directly on the main recipe view. Flag for follow-up combines
the former To edit and Deletion review queues. Admin → Recipes groups the queues and
Recipe tags. Each recipe appears once in Follow-up even if it carried both legacy flags.
Clearing Follow-up clears both flags. Hidden catalog recipes leave browsing and
suggestions but remain openable from existing plans. Workflow flags are admin-only,
persist through catalog sync/import, and do not transfer to recipe copies. Private
recipes in other households never appear in these queues.
The web-only Draft recipes tab lists hidden catalog entries, unfinished recipes in the
configured private catalog, and drafts started in the admin panel. Hidden catalog entries
open the existing recipe editor. The draft editor stores changes and uploads privately in
PostgreSQL. The source files stay intact and draft saves do not publish a recipe.
Prioritize cooking adds a recipe to the Cook priority queue for cooking, review, and photos.
Tag photos as good adds a recipe to the admin-only Photos good queue.
Tag photos as bad adds a recipe to the admin-only Bad photos queue. Good and bad clear each other.
Recipe management shows an optional, private Admin notes field. Tags, visibility changes
and Kitchen-tested save the typed note together with the action. The same note appears in
the matching recipe queues and can be saved on its own.
The gallery shows Edit photo credit below a selected catalog photo and inside its info popup.
Admins can edit existing or uploaded photos and reset to the original credit.
Admin → Ingredients groups Catalog and Review. Catalog lists the shared pantry and grocery options and ingredient
names from public recipes. Admins can add an item, rename it, change its pantry section,
remove it from the shared choices, or combine it into another entry. Combined names resolve
to the kept entry in grocery search and when grocery lists are built. Recipe ingredient text
and personal pantry entries retain their original data. Ingredient review still records
proposed answers independently.
Admins also edit tags, name, servings, time, ingredients and steps directly in Overview,
with inline Save changes, Discard changes and Save as copy controls. There is no separate
admin Edit mode. The gallery and management controls remain available; failed saves keep
the draft, and saved changes show a confirmation. Ordinary users retain their existing view.
The step editor has a Remove button for each step. Removing a row also removes its amounts
and Prep flag; remaining steps renumber automatically. Save persists the removal, while
Discard changes restores the saved steps.


Recipe detail add controls reflect membership in the current plan: already included recipes
show "Remove from this plan". Successful adds/removals show a brief confirmation popup.
On iPhone the toolbar plus becomes a minus,
with a matching VoiceOver label; the add action is beside the heart rather than in the ⋯ menu.
Hide and To try remain available for recipes on the plan.

- **Must:** keep line breaks and `- ` bullets in a step; `Heading:` reads as a label. Show the
  amounts for each step under it. Show a Prep chip on tagged steps. Inline timers are disabled
  on iPhone and web: opening Cook does not parse durations or create countdown controls.
  Timer code is retained for a far-future revisit after performance and usability review.
- **Must not:** write the catalog because Cook was opened or Prep was toggled.

**Editing recipes.** Save edits in place for this kitchen (same id). Copy is opt-in. Restore is
available once an overlay exists. Editing covers name, servings, minutes, ingredients, each
step, and that step's amounts. Kitchen-owned recipes save to their own row.

- **Bug if:** after Save the recipe id changes, the catalog row changes, or Restore creates a
  third recipe; a later catalog publish silently deletes overlays.

### 6. Grocery list

Built from this plan's meals: one line per item, amounts combined, checked off in the store.
Chips under the title filter by store (All, No assigned store, then each household store).
Sections follow the aisle. Each line names the meals that use it. Share is in the header; **+**
adds a custom line. The Grocery tab badge counts items still to buy.

![Grocery list filtered to one store](images/grocery.png)

- **Must:** merge the same item (lime/limes, hyphen/space, aliases). Sum amounts and show which
  meals use each line. Keep pantry items on the list, marked owned. Keep never-shop staples
  (salt, oil) on the list and checked. Keep leading numbers in names (`2% milk`).
- **Must:** custom lines ("paper towels") never become catalog ingredients. Typeahead uses the
  grocery catalog only; Add item shows the single best match. Check marks survive a rebuild.
- **Must:** each item can be given a store and an aisle, and the choice is remembered. Aisles can
  be renamed, numbered, and reordered. The list can be filtered by store.
- **Must:** completed items can be shown or hidden from the bottom of the list. "You'll use
  this in…" lists only meals on the current plan. **Save substitution** applies the chosen
  replacement and keeps the item page open. My kitchen uses the same save action.
- **Must:** share, email, or print what's left to buy, grouped by aisle, for the selected store.
- **Bug if:** a rebuild duplicates lines or drops amounts; black pepper is filed as produce.

### 7. My kitchen

Pantry, staples, substitutions, stores and aisles, and family portions, all reachable from More
→ My kitchen (not buried in Settings).

- **Must:** "Have this item" marks grocery lines owned; amounts are optional. Always-checked
  staples are a short list, not a second inventory.
- **Must:** a substitution (bone-in thighs → boneless) renames the grocery line for this kitchen
  only and can be removed; the catalog recipe stays as written.
- **Bug if:** checking "have" deletes the grocery line; a substitution renames the catalog
  ingredient.

### 8. Weekend prep

Chop, mix, and portion once for this plan's meals; cook fresh later. Not "cook Sunday, reheat
all week."

![Weekend prep: progress, section bars, and an open vegetables list](images/prep.png)

- **Must:** build from this plan only. A recipe with steps tagged Prep uses only those. Otherwise
  the app picks make-ahead sentences (knife work, grating, sauces, marinades), never anything that
  needs heat or happens at serving.
- **Must:** group by what's being prepped across meals (one potatoes row for two meals), or by a
  step's heading ("Make the tzatziki: …" → "Make tzatziki"). A dressing with no name stays with
  its own meal.
- **Must:** the screen is grouped into sections by what the food is: Vegetables; Aromatics, herbs
  & citrus; Protein; Cheese & dairy; Sauces & dressings; More prep. One row per item however many
  meals use it; never one row per meal. Sections collapse with an arrow and remember it.
- **Must:** a row is named for what the steps say to do, with the amount under it:
  "Peel and mince garlic · 14 cloves garlic", "Wash and thinly slice mushrooms". The name merges
  every meal's verbs: wash, then peel/trim, then one cut ("Rinse and chop cauliflower"); cuts that
  differ become "chop". Onion, garlic, ginger and the like sit with herbs and citrus, aromatics
  first.
- **Must (#78):** a closed row shows only the check circle, name, amount, and a chevron. Opening it
  shows 👍/👎 beside the chevron and each different step once: the meal's cook day on the left
  (MON, TUE; blank when unscheduled), the step, then each meal that uses it as a light purple pill
  that opens the recipe. No coral links, no grey left bar, no day labels on closed rows.
- **Must:** a progress ring (done of total) and one bar per section at the top; tapping a bar
  jumps to that section. Web (#220): instead, "N of M done." with one bar under the title, and
  uppercase section labels with "N of M". One item is open at a time (the first not done): its
  steps, "Split between" (each meal and its cook day, opening the recipe), Done / Skip (both open
  the next item not done), and "Worth prepping ahead?" 👍/👎/flag (the same question as the
  check-off bar); 👎 or the flag opens "What's wrong with this step?", saved as the 👎's note.
- **Must:** check-off works like the grocery list: a done item leaves its section; "Show
  completed" brings done items back, faded, at the bottom of their section. Checking an item
  shows a bar with Undo and "Worth prepping ahead next time?" 👍/👎.
- **Must:** every item can take 👍/👎 (on the open row, and from the check-off bar) whether it's
  checked or not. 👎 asks why: better done day-of, didn't keep well, too small to bother, prep it
  differently, not a prep step. Votes and reasons are saved for review only (GET
  /dev/prep-feedback); they don't change what Prep shows yet.
- **Must (#78):** a dashed "Missing a prep step?" card ends the list. It opens a sheet: 1 · pick
  the meal (by cook day, with how many of its steps aren't in prep; Change goes back), 2 · pick the
  step that should be prep, 3 · optional "Why do it ahead?", then Add to prep and a confirmation
  (Add another / Done). The step joins this household's prep right away, marked "Added by you",
  and can be removed from the same sheet. Saved in prep_step_feedback (reason "missing", with the
  note) for review; 👍/👎 never overwrite it.
- **Must not:** include last week's meals, leftovers, or "wash your hands"-type steps.
- **Bug if:** a recipe not on this plan appears; tagging Prep copies the recipe or edits the
  catalog.

### 9. Account and household

An invite link adds another account to the same household (plan, grocery list, pantry). A member
can be removed from Account & security, which ends their access. Password change, sign out, and
sign out everywhere live there too.

- **Must (#64):** Privacy has **Download my data**: one JSON file (GET /api/household/export) with
  everything stored for the household (plans with meals, grocery lists and prep, pantry, filters,
  favorites, hides, ratings, prep votes, substitutions, stores and aisles, recipes added, Taste Lab
  answers). Never password hashes, session, invite or reset tokens, or other households' data.

### 10. Across the whole app (UI principles)

- Phone-first; the website is the same app in a wider layout. Plan and Grocery are the daily
  screens; Recipes is always one tap away.
- Show amounts wherever groceries matter. Don't bury the pantry, editing, or filters.
- Photos: ours or the user's only, never third-party app photos. A catalog recipe is listed only once its
  steps are rewritten and it has a photo we may use (`data/recipe_photos.json`).
  A photo made with AI (`"ai_generated": true`, or a file named `…_ai-generated.png`) gets a
  purple sparkle tip on the recipe page saying so.
  A photo taken for a different recipe (its entry's `recipe_id` isn't this recipe's archive id,
  or `"shared_photo": true` with no `recipe_id`) gets a tip saying it's from a similar recipe.
- Works at the largest text sizes: rows wrap or stack instead of breaking words; section headers
  stop pinning; menus and grids grow or drop to one column; nothing hides behind the tab bar.
- Never show state by color alone.
- Help text that explains a feature is a *tip*: a purple sparkle star on a pale purple rounded
  card, placed right beside the control or content it explains. Draw tips with `StarTip(id:)`
  on iPhone and `<Tip id>` on the website; both carry the id so `scripts/list_tips.py` can list
  them. Empty-state messages ("Nothing selected yet…") stay plain text, not tips.
- Don't add menu items, tabs, or other navigation without an explicit product decision.
- Errors are in plain words, on the screen they belong to, and say how to recover.
- An `/api` request no route takes gets JSON (404 `not_found`, or 405 `method_not_allowed` with
  `allowed`) and a server log line naming the app build (`X-Dinnerdesk-App`), so a server/app
  version mismatch can be found from the log.
  Unavailable actions offer retry/support guidance rather than HTTP codes or instructions
  for the user to update the server. iPhone logs rejected request methods and paths for
  diagnosis, without logging request bodies or query values.

---

## Screens and flows

| Screen | Job |
|---|---|
| **Plan** (This week) | This week's meals, list or grid. Badge is meals not cooked. Suggestions arrive as a proposal to review. |
| **Recipes** | Browse and search any time; open a recipe; add it to the plan. |
| **Grocery** | Built from the plan; filter by store; check off in the store. Badge is items still to buy. |
| **Prep** | Make-ahead work combined across meals. A tab on larger phones, always under More. |
| **More** | Weekend prep, My kitchen, Taste Lab, Quick start, Settings. |
| **Taste Lab** | Swipe meals or suggest plans. Edit filters and swipe history. |

**Main flow:** Recipes or Suggest meals → review and approve → schedule on days → grocery list
builds → shop → prep → cook.

**Not built yet:** template dinners (pick format, protein, base, sauce → generate a recipe) and
"make this a meal" (attach sides to any recipe). See #88 and #89.
Template previews remain faded and labelled Coming soon; creation/menu/list controls are
disabled, including old family links, until the template workflow is ready.

---

## Architecture

### Shared systems and platform consistency (#288)

The API owns household permissions and food/planning rules. Clients own presentation,
navigation, cache and operating-system integration through reusable services, models and
components. Class-based services, native value types, React hooks and pure domain functions
are used according to their responsibilities. See `PLATFORM_CONSISTENCY.md` for the source
inventory, confirmed gaps and intentional platform exceptions (admin is web-only).

`shared/filter-options.json` is the only editable catalog of diets, allergens, avoids,
cuisines, proteins, cook times and diet-specific protein choices. Run
`python scripts/sync_filter_options.py` after changing it. It generates the Python catalog,
web `FilterOptions` adapter, iOS `FilterOptions` model, Android `FilterOptions` object, and
Taste Lab's filter lists. Generated sources are committed so normal app builds and startup
do not require the generator or a network request. `--check` and pytest detect drift.

All filter editors offer the same choices. Protein preferences include seafood and plant
proteins for pescatarians, plant proteins and eggs for vegetarians, and plant proteins for
vegans. The strictest saved exclusive diet determines the available proteins; gluten-free
and dairy-free remain additive. Every client offers Any time, 20, 30 and 45 minutes. Legacy
Asian/Seafood preferences are still expanded by the server, and saved custom allergies are
retained even though poultry and red meat are no longer offered as allergy chips.

Report reasons for recipes, grocery items and prep have a single definition in
`shared/report-options.json`. `python scripts/sync_report_options.py` generates the server
`ReportCatalog`, web `ReportCatalog`, and native typed reason enums. The request models
derive validation from that vocabulary. Admin inbox recipe/grocery labels come from the
same server catalog, and prep labels use it too. Missing-prep-step reports remain a separate
action, not an extra downvote choice. Existing reason ids, optional prep reasons, note limits
and admin authorization remain unchanged. Tests and `--check` reject drift.

### Stack

| Layer | Choice | Why |
|---|---|---|
| Phone app | Native iOS (SwiftUI) in `ios/` | The main app. Not a web wrapper. |
| Website | React (Vite) in `web/` | Same API; the wide layout. |
| API | Python FastAPI in `app/` | Matches the archive tooling; simple CRUD. |
| Database | PostgreSQL on Railway (`DATABASE_URL` required) | One managed database; no file fallback. |
| Auth | Email + password, session cookie, household invites | Guest household only when sign-in isn't required. |
| Email | Resend (password reset) | |
| Taste Lab site | `tastelab/` | Data-collection site, also served at `/tastelab`. |

### Data

- `data/` is the **archive**: a readable JSON snapshot of the recipe library, not the app's
  database. Import scripts load it into PostgreSQL.
- The live schema is `app/db/schema.sql`. `init_db` creates tables and adds missing columns
  on startup, so schema changes take effect on server restart.
- Beyond recipes, plans, grocery, pantry, and prep, the database holds: favorites, To try,
  hides, recipe overlays, substitutions, users, sessions, invites, password resets, remembered
  store/aisle per item (`grocery_places`), meal 👍/👎 (`household_meal_ratings`), prep step
  votes (`prep_step_feedback`), prep check-offs, and Taste Lab sessions, people, and events.
- Ingredient photos live outside Git (`GROCERY_PHOTO_DIR`); the repo holds only the name mapping.
- **Test households** (`households.is_test`, set with `scripts/set_test_household.py`) use the
  app like anyone else, and their requests count in performance logs and stats. Their food data
  (recipes, ingredients, shopping, plans, 👍/👎, prep feedback, Taste Lab) is not real eating
  habits, so anything that learns across households must use `app/insights.py` to leave them out.
- **iPhone keeps a copy on the device** (`ios/dinnerdesk/ResponseCache.swift`). The plan,
  recipe list, grocery list, prep, household prefs, full recipes for planned meals, favorites
  and To try, and all photos are saved after loading. Screens show the saved copy at once and
  ask the server only when it is stale (`Freshness`): once per launch, after 10 minutes, after
  a change that affects it, or on pull-to-refresh. Saved recipes are reused for a day, photos
  until the path changes. Changes made on the phone (checked groceries, moved meals) are saved
  as they happen, so a relaunch with no signal shows the list as it was left. With no signal,
  screens show the saved copy and a banner rather than stopping the app; changes made offline
  are not queued yet, so they are lost at the next refresh. Signing in as another
  account clears the copy. The server rebuilds groceries on every change, so the app reads
  the list (`GET`) and only pull-to-refresh asks for a rebuild.

### Code map

```
dinnerdesk/
  README.md              setup and running
  docs/                  DESIGN (this file), TODO, TESTER_CHECKLIST, PRIVACY,
                         reference notes, and screenshot folders ("… to do")
  app/                   FastAPI: routes.py, auth_routes.py, taste_lab.py
    db/                  schema.sql, database.py (init_db), seed.py, catalog.py
    domain/              pure logic: grocery, suggest, taste_rank, prep, search,
                         diet_filter, categories, …
  ios/                   SwiftUI app
  web/src/               React app (pages/, api.js)
  tastelab/              Taste Lab site
  data/                  recipe archive (JSON), templates, photo allow-list
  food/                  our recipe photos
  tests/                 pytest; database tests need TEST_DATABASE_URL
  scripts/               imports, tips list, one-off fixes
```

Domain code in `app/domain/` does no I/O, so it can be unit tested without a database.

### API

Routes live in `app/routes.py`, `app/auth_routes.py`, and `app/taste_lab.py`, all under
`/api`. The interactive API docs are turned off on the server. Errors are JSON
`{error, detail}`.

Unknown API paths return 404; unsupported methods on known paths return 405 with the
allowed methods. Diagnostics inspect included API routers as well as direct app routes,
exclude the website fallback, and log the requesting app build without crashing.

### Outside services

Build it ourselves by default, and prefer data tables we own (ingredients, nutrients, package
sizes) over live calls. Outside services only when a feature needs one: USDA FoodData Central for
nutrients, retailer programs for shop-my-list (notes on #90),
HealthKit for nutrition sync.

---

## Decisions

- Native iOS and the website both ship; iOS is SwiftUI.
- Accounts are optional; guests have separate kitchens and a nonblocking data-loss warning.
- Suggestions are a proposal to approve, never an automatic replacement of the plan.
- Suggestion review prioritizes meal choices and decisions; explanatory copy is saved for tips.
- Diets and avoids are hard filters everywhere (Recipes and suggestions).
- Prep check marks follow the meal and step, so they survive regrouping.
- Template rules are still open: families are JSON lists of recipes, not a slot generator.

**Reference notes:** grocery retailer programs are on #90 · [`PRIVACY.md`](PRIVACY.md).

Plan removal confirms the selected meal count with singular/plural wording. On iPhone,
accessibility text sizes open a full-height, scrolling confirmation with reachable Cancel.

Suggested-plan review omits explanation text following the October 9 layout review.
Approved plans also omit suggestion commentary and internal decision/swap counts.

Embedded Taste Lab uses the host screen’s Taste Lab title and suppresses repeated branding;
inner headings still name the current step and Back still navigates within Taste Lab.

Taste Lab suggested meal names and swap headings wrap to their full length; cards grow
with the title and decision controls remain in the scrolling flow.

Taste Lab exhausted results use a prominent recovery panel explaining filters/passes and
linking to Edit filters; saved allergies and passes remain intact.

The iPhone recipe options control opens the shared scrolling menu sheet, with a 44-point
tap target, so long labels and accessibility text sizes remain reachable.

Grocery detail shows an ingredient photo only when available; missing/failed photos leave
no empty photo box. Individual food assets are supplied through GROCERY_PHOTO_DIR.

Substitution names move to stacked rows when the horizontal layout cannot fit; full
ingredient words remain readable at accessibility sizes.


### Screenshot review — October 9, 2026

- Custom allergies and avoids use ingredient search and explicit selected-food rows on
  iPhone and web Settings. Search includes catalog foods and recipe ingredients belonging
  to the shared catalog or this household; every query word must match. Typing alone does
  not save a restriction. Existing custom choices remain removable, and selected food
  names are stored intact, including commas, in the shared filters.
- (#85) Matching ignores accents ("jalapeno" finds jalapeño) and accepts singular forms
  ("tomatoes" → tomato, "strawberries" → strawberry) and longer words inside compound names
  ("berries" → blueberries). The exact food comes first. Matches show as "+ name" chips. The
  Filters header shows "Saving…" then "✓ Saved" after every change (announced to VoiceOver).
- Recipes search uses the cream surface and line border rather than a system white field.
- Meal-removal confirmation uses 20-point title, 17-point body/actions (scaled for Dynamic
  Type), and a content-sized sheet at standard text sizes. Accessibility sizes retain the
  scrolling full-height sheet. Cancel remains reachable.
- Account & security shows the signed-in identity once, offers Reset password by email,
  and lets the household name be edited. Other household members remain manageable;
  the current user's duplicate member row is omitted. Reset email is sent only on tapping
  the action, never just by visiting the screen.

### Recipe instruction attribution and suggestion review (Oct 9)

Recipes with existing Dinnerdesk-authored rewrite provenance, show “Instructions customized by Dinner Desk” above Cook steps on iPhone and web. The importer retains the original rewrite source. This editorial label does not indicate kitchen testing. Private recipe revisions and original backups stay outside Git; publishing them requires the explicit catalog import.

Suggestion review uses one navigation heading, photo-corner circular swap buttons with recipe-specific accessibility labels, and adjacent approve/suggest-another actions where space permits. All food photos use shared square components with center-cropped fill across iOS, web, and Taste Lab. Photo shape stays square at every meal count and text size. Very short screens, additional meals, and accessibility text can scroll. Clients derive the visible note directly from existing `instructions_source` and `instructions_copied_from_third_party` provenance; there is no additional customization flag in the catalog or API. Improve suggestions is below the actions. The current-plan explanation is retained as a hidden `plan.proposal-keeps-current` tip on web.

Selected tabs use bold labels on iPhone and bold underlined labels on web, with aria-current
on web links. Selection remains visible without relying on accent color.

Plan ⋯ omits Review pending suggestions and Choose my own meals. New meal plan requests
four suggestions; Recipes remains the entry point for adding individual meals. Loading a
saved proposal must not open the review sheet automatically. A “Review saved suggestions”
button on the main Plan screen opens it explicitly; closing review preserves the proposal.

Prep completion uses PUT /prep/{id}/steps and task JSON as its sole store. Startup migrates
legacy per-step checks into task JSON before dropping the old table; completion follows
step identities when tasks regroup. Deploy API and app together: the duplicate PATCH step
endpoint is retired.

Plan list rows show full wrapping titles and a Schedule button outside editing. iPhone
normal list thumbnails are 96-point squares, with servings beside Schedule and compact row
spacing so four meals and Add meals can fit at normal text size on iPhone 16. Editing and
accessibility use 160-point squares; accessibility stacks titles/controls and allows scrolling.
Web list thumbnails retain their existing dimensions.

Declining replaces the proposal in place: the review stays open and current plan/groceries
are not reloaded. A failed replacement leaves a retry action; the declined plan cannot be
approved or modified again.

The grocery “You’ll use this in…” heading uses the full content width and a secondary
heading font, wrapping naturally only when needed at large text sizes.

Selecting any primary tab returns to its main page and resets local navigation/search
state, whether switching from another tab or tapping the selected tab again. On iPhone,
reset the destination before selecting it; tab-bar taps and in-app tab links share this
behavior. For example, Grocery → garlic → Plan → Grocery must show the grocery list.
Saved data and the current meal plan remain intact. On web, primary navigation remounts
the destination screen without reloading the page.

Suggestion review shares Taste Lab’s bordered cards, coral swap badges, and aubergine approval styling. Integration of #31 preserves the later compact heading, square photo layout, circular swap controls, and declined-proposal retry state.

Screenshot follow-up: adding a fifth or later suggested meal keeps the four-meal photo
height calculation, with scrolling for extra rows. The replacement picker uses the cream
page background, rounded photos, dark meal names, and a visible search field. Empty
replacement results and filter-related plan errors link directly to Filters. Empty plans
group New meal plan and Add meals together in the center.

Odd-issue integration (October 9): pantry search supports keyboard selection and a clear control; the tab highlight stays within the system bar while selected labels retain bold type. Quick-start tour steps include screen illustrations. Guest Taste Lab answers persist by browser identity. Prep task names derive from recipe content. AI photo metadata controls a purple-star tip independently of instruction provenance.

Household lifecycle: every account has a kitchen, including solo households. Owners can transfer ownership and designate admins. Owner/admin removal separates members without deleting accounts. Creators must choose a successor before leaving, joining another household, or deleting their account while members remain. Household deletion moves each member to an empty solo household. Retained meal votes are stored separately without account, household, browser or session identifiers. Existing households assign ownership to their earliest member. App Review notes: Settings → Account & security → Delete account; confirm with the account password.


The Recipes meal strip reserves text space that scales with Dynamic Type. Its initial
load and switching weeks start at the first meal; only adding meals to an already shown
week scrolls toward the newest meal. Changing weeks resets an already-scrolled strip to
the beginning, even when meal counts match. Cooked meals fade only their photos; names
retain their normal text contrast.

Android review fixes: internal links use the configured HTTPS API origin (including its
port). Household export never follows redirects. Family portions can be saved after an
initial preferences-load failure; only an unchanged, known saved value skips the write.
Grocery and My kitchen use **Save substitution** for saving replacements.


Android persistence: streaming responses are consumed on the IO dispatcher. API errors
prefer the server's user-facing explanation. Activity stop preserves navigation and pending
pickers. All grocery preference updates share one serialized read/merge/write; Store display
settings do not resend stale store/aisle lists. Aisles are saved only after a successful load
and an edit. Portion writes run in order, including a change back to the old value while a
save is pending. Pantry batch failures keep unsaved picks visible for retry; item flags and
quantities save independently of placement loading. Recipe suggestions load on entry and
recipe action errors remain visible beside the loaded recipe.


## Accessibility across clients — November 3, 2026

Use `AdaptiveActions` on iOS and Android and `adaptive-actions` on web for groups of
adjacent text actions. Keep the actions side by side when their labels fit at the user's
text size. Let them reflow vertically when space runs out, preserving action order and
tap targets. The first-open privacy links use this pattern on all three clients.

Web recipe editor fields have connected labels and unique IDs per editor. Step instructions,
prep toggles, amounts and move buttons identify their step. Kitchen amount/store/aisle controls,
store creation, grocery substitutions and invite links have accessible names. Keyboard focus
uses an explicit outline. The web feedback form accepts dropped screenshots and keeps
the file picker keyboard reachable. Sign-in,
password reset and recipe creation errors are alerts; successful account actions are status messages.

Android shared text fields retain their accessible name after entry, including passwords.
Switch rows expose one labeled switch with its checked state and a single toggle action;
tapping either the label or switch changes it once. Shared buttons expose button roles,
segmented controls expose selected tabs, and errors use polite live announcements. Shared
icon, rating and segmented controls use 48dp targets. Muted/coral text uses the same darker
palette as web and iOS; section headers and placeholders stay opaque. Cooked meal photos fade,
while their names and controls retain contrast.

iOS recipe import/source/ingredient fields and numbered instructions have explicit labels,
as do recipe-report and general-feedback details. Rating buttons have a 44-point minimum
design height that grows with Dynamic Type. Existing Reduce Motion handling, opaque section
headers and cooked-meal text contrast remain in place.

These changes require hands-on VoiceOver/TalkBack and largest-text acceptance; compilation
and source checks do not establish accessibility conformance.


### Ingredient identities (#178)

Ingredient names in catalog import, recipe ingredients, groceries, pantry, substitutions
and store/aisle assignments use `ingredient_name` from `app/domain/pantry_catalog.py`.
It normalizes case, Unicode and whitespace and resolves known catalog aliases/plurals.
Unknown custom names stay normalized without being published to the shared catalog.
An ingredient identity is shared; pantry contents, substitutions, grocery renames and
store/aisle choices belong to the household. Editing one of these never renames the
shared ingredient or changes another household's preferences. Grocery search continues to use the shared catalog; custom additions do not
modify that catalog or appear in another household.
Legacy aisle spellings resolve through the same normalizer during rebuild and refresh.


Existing ingredient records can be reconciled with `python -m app.db.ingredient_cleanup`.
The default is a read-only preview. Maintenance application requires `--apply --backup PATH`,
uses one transaction, saves the original affected tables to a new JSON backup first,
rewires all four ingredient foreign-key references, and refuses conflicting package
metadata or different store/aisle choices for aliases in the same household. It retains
pantry rows and their quantities/check-offs, report snapshots, and household boundaries.
It is not a startup migration and has not been applied to production. Review the preview,
resolve conflicts and approve application before running it on a live database. Backups
contain private household data and should be stored outside the repository.
This issue's ingredient-name work does not change recipe titles, login names, quantities
or the set of available aisles.
