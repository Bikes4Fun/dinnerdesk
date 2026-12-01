# Dinnerdesk tester checklist

*Updated Oct 9, 2026 · Branch: `merge_all_issues` · Odd-issue PRs #51–57 integrated; 209 tests and iPhone/web builds pass. Record the app/server version you actually test.*

**Daily: do only the five checks below (about 10 minutes).** Use one platform; alternate iPhone and website. After a relevant change, pick its extra checks. Before a release, cover both platforms. You do not need to repeat the whole checklist every day.

## Daily essentials

### User-visible recipe status parity (#288, November 11)

- [ ] Open the same reviewed recipe on web/iPhone/Android. Its main photo and thumbnail show
  Reviewed. A tested photo also shows its tested badge. Approval controls remain web-only.
- [ ] Page between distinct photos: credit/source and AI/shared/tested notes follow the
  displayed photo. Android's info button opens the recorded credit and safe source link.
- [ ] Compare the Reviewed filter, deduplicated gallery and prep amounts/storage/feedback
  on all clients. Test existing cached recipes too; missing metadata must not imply testing.

### Admin recipe management (#167)

- [ ] Web admin: open a catalog recipe. Without selecting Edit, tag as To edit; hide it from everyone;
  request deletion. Admin → Recipes to edit shows it in each matching list after refresh.
- [ ] Hidden recipes leave normal browsing/search, but existing plans still open them.
  Show to everyone restores them. Deletion review keeps the recipe intact; Keep recipe
  cancels the request. Remove To edit tag clears only that tag.
- [ ] In Draft recipes, find a hidden recipe and an unfinished private catalog recipe.
  Open both, then save a new draft with a photo. Reload as an admin and verify the draft
  persists. As a regular user, verify it stays out of search.
- [ ] Prioritize cooking on a catalog recipe, then find and remove it in Cook priority.
- [ ] Tag a recipe's photos as good, find the recipe in Photos good, and remove the tag.
- [ ] Type an Admin note and tag the recipe To edit without clicking Save notes. Verify
  the note after reload and in the queue. Select an existing catalog photo, open its credit
  editor from the photo info popup, save a preset, then reset to the original credit.
- [ ] In Ingredient catalog, add and rename a test item, combine it into an existing item,
  and search for the old name from Grocery. Remove a test catalog item and check that it
  leaves the shared pantry choices while personal pantry entries remain available.
- [ ] Ingredient fixes still appear and link to the in-app recipe when matched. Regular
  users cannot access these controls/lists; another household's private recipes stay private.
- [ ] Web admin: in Overview, edit recipe fields directly and Save changes. Refresh and
  confirm persistence. Discard changes restores the saved recipe; a failed save retains the
  draft. The photo gallery appears once, and Cook, review, queue and plan controls still work.
- [ ] Remove unwanted steps, including empty ones. The remaining steps renumber and keep
  their own amounts/Prep flags. Save and refresh: removed steps stay gone. Discard restores
  unsaved removals, and Add step still works.

### Admin recipe review (#167, November 11, 2026)

- [ ] Web admin: toggle Review on the main recipe thumbnail without opening it. The badge,
  Reviewed filter and detail checkbox update together; heart/plan controls still work.
  Regular users see only the badge, never the Review button.
- [ ] Toggle To edit beside Review, refresh, and check Admin → Recipes to edit. Toggle it
  off to remove it from the queue. Regular users see neither admin button.
- [ ] Create from a template is faded, labelled Coming soon, and cannot open a creation
  flow from its cards, add menu, template list or an old family link.
- [ ] A tested photo with an exact duplicate shows once, with Developer tested overlaid.
  Review toggles do not create photos. Distinct photos remain separate; deleting the displayed
  duplicate group does not bring back another identical copy.
- [ ] On web, an approved recipe shows Reviewed over the main photo and regular-user
  thumbnails, even when its photo has no Developer tested metadata. A photo that is also
  tested shows both overlays without adding an image; unchecking review removes only Reviewed.

- [ ] As admin, open a recipe and check Kitchen-tested. Refresh and confirm its
  Reviewed badge on the detail page and recipe cards/search rows on web, iPhone and Android.
  With iPhone VoiceOver, a reviewed Coming soon tile also announces “Kitchen-tested by Dinner Desk.”
- [ ] As a regular user, see the badge and use the Reviewed filter, including with Favorites;
  there is no review checkbox. Unchecking as admin removes the badge and filtered result.
- [ ] A copied recipe starts unreviewed. Photo credits and Developer tested photo badges
  are independent of recipe approval. Failed review saves show an error and keep the old state.

### Shared filters and tour wording (#288, November 8, 2026)

- [ ] On web, iPhone and Android, compare Settings filters: diet, allergy, avoids, cuisine,
  protein and cook time choices agree. Android includes 20 minutes and the individual
  cuisines/proteins rather than only Asian/Seafood.
- [ ] Choose pescatarian: salmon, shrimp, white fish, scallops and plant proteins remain;
  meat choices disappear. Vegetarian offers tofu, tempeh, beans and eggs; vegan omits eggs.
  Gluten-free/dairy-free combine with the chosen diet. Save and reopen on another platform.
- [ ] Existing saved poultry/red-meat allergies remain as custom values; legacy Asian and
  Seafood preferences expand to their individual choices without dropping other settings.
- [ ] Replay Quick start on all three clients. The AI explanation and feature descriptions
  match, remain readable at large text sizes, and Skip/Back/filter saving still work.
- [ ] On each client, submit a recipe, grocery and prep report with a reason and note. The
  reason choices match across clients; admin Inbox shows those same labels and all notes.
  Plain prep votes still work without a reason. Missing prep steps use their separate action.
- [ ] On web, downvote an expanded prep task without checking it off: choose a reason,
  add a note, send, and reload. Both remain visible. Retry with networking disabled:
  the editor keeps the draft and shows an error; restoring networking allows retry.
  Prep feedback uses only thumbs up/down; there is no separate flag button.

- [ ] **Cook opens promptly:** open a recipe, switch Overview → Cook → Overview. Steps and amounts remain readable; no freeze, crash, or timer buttons.
- [ ] **Plan controls work:** add a recipe, then remove it. Toolbar/bottom controls agree, confirmation appears, and there is no duplicate meal.
- [ ] **Suggestions preserve your plan:** request four meals and swap one. The current plan/groceries stay unchanged until approval. Approve and confirm the reviewed meals become the plan.
- [ ] **Groceries match the plan:** amounts combine for shared ingredients. Removing one meal preserves ingredients still needed by another. Check an item and refresh; its check persists.
- [ ] Filters still apply: inspect the suggested meals against your saved diet/allergies/avoids. Reopen the app/page and confirm the plan remains saved.

## Recent changes — pick only what changed

| Area | Quick check |
|---|---|
| **Suggestion layout** | **Restart with saved suggestions: Plan opens, not the review sheet.** Tap **Review saved suggestions** to resume. **Photos are square everywhere:** check suggestion review, plan list/grid, recipes/detail, groceries/detail, and Taste Lab (intro/swipe/plans/swap) at narrow and wide widths. Missing photos use square placeholders; unavailable ingredient photos disappear. Swap picker uses cream styling and searchable, full names; empty results link to Filters. Empty-plan actions sit together. Check four meals at normal text and reachable actions at large text. |
| **Decline / retry** | Decline replaces only the proposal. A failed replacement offers **Try another suggestion**; a declined plan cannot be approved or edited. |
| **Recipe photos** | On web and iOS, add several photos to a recipe you can edit. Swipe or use Previous/Next; count and AI/shared attribution follow the displayed image. Make another photo primary; reopen and check recipe cards and planned meals use it. Adding photos preserves the old primary; a recipe with no photo uses its first upload. Hover/focus the small ⓘ on web or tap it on iOS; verify the credit follows each photo and a recorded source link opens. Test an upload, a known catalog/AI credit, and an unknown source. Test a bad image, retry, a copy, large text, and a non-admin catalog recipe (view only). |
| **Recipe detail** | ⋯ stays open and all options are reachable. Favorite, To try, Hide/Unhide, servings, Edit/Restore, and instruction attribution work. Search uses the cream palette. AI-tagged photos show the purple-star attribution tip. |
| **Taste Lab** | **Try both entry buttons:** Swipe meals skips the quiz and ends without forcing plans; Suggest plans works without swiping. Intro photos/heading/buttons have breathing room; scroll if needed at large text. Edit filters in either mode. Like/pass, swap/More options and reject work; answers do not repeat. Three plan approvals finish; **Done for now** ends early. Empty results offer recovery. |
| **Mark cooked (#104)** | iPhone, Android and web. Edit → select two uncooked meals → **Mark cooked**: both fade and move under Cooked, they stay selected, and the button now reads **Mark uncooked**. Tap it: both return to their days. Select one cooked and one uncooked meal: the button reads Mark cooked. ⋯ no longer lists Mark all cooked; Select all → Mark cooked does the whole week. ⋯ no longer lists **New meal plan**: the orange button under the meals opens suggestions, on an empty plan too (website: check both, since the empty web plan had no button before). **Saved plans & history:** decline a suggested plan, then open history: the declined plan is not listed. Past weeks and the approved current plan still are. |
| **Plan / drafts** | **iPhone 16, normal text:** four meals, full names, Schedule controls, and Add meals should fit without scrolling in the main list. Photos stay square; larger text can scroll. **Edit:** checkbox sits on the right; Schedule/votes and servings use two rows when they fit, stacking at large text. Select/remove, change portions, vote and Done work. Full names, cooked/undo and removal confirmation remain readable. Save/load/delete a draft; active plan is protected. |
| **Filters** | Pantry search supports clear, keyboard arrows, and Return. Filter search: “bell peppers”, “ground”, “tomatoes”, “strawberries”, “jalapeno”; matches appear as **+ chips**; tap one, see **Saving… → ✓ Saved**, reopen, then remove it. Try “crimini” → cremini, “sandwhich” → sandwich, and “chedar” → cheddar in Other-food and grocery substitution search (when those foods exist). Correct spellings rank first. “Red bell pepper”/“red bell peppers” appear as one choice; green and yellow peppers remain separate. Other-food queries must still match every word; “crimini onion” must not return cremini mushrooms alone. Unknown searches show no unrelated results. **None** clears selections. |
| **Grocery / kitchen** | **Set Family portions to 8:** an unplanned recipe shows 8, adding it scales groceries, and new suggestions use 8. Existing meals keep their portions; an explicit recipe choice wins. Missing photos leave no empty box. On iOS and web, enter a replacement and tap **Save substitution**; the grocery line updates and the item page stays open. Web My kitchen → Substitutions labels the second field **Replacement item** and uses **Save substitution**. Substitution, pantry, stores/aisles and completed-item controls persist. |
| **Weekend prep** | Items sit in food sections (Vegetables, Aromatics…, Protein, Sauces), one row per item even when several meals share it. Collapse and reopen a section with its arrow. Check an item: it leaves the list, the ring and its section bar move, and a bar offers Undo and 👍/👎 (👎 shows reasons). **Show completed** brings done items back faded. Closed rows show no thumbs or days; open one (name or chevron) for 👍/👎 (👎 asks why), each step with its cook day on the left, and a purple recipe pill that opens the recipe. At the bottom, **Missing a prep step?**: pick a meal, a step, add a note, Add to prep; it appears as "Added by you", and Remove from prep in the same sheet takes it out. Refresh: check-offs, votes and added steps stay. |
| **Saved on iPhone** | Open every tab once, then switch between them: no spinners or reloading. Turn on Airplane Mode and relaunch: Plan, Recipes, Grocery, Prep and planned/favorite recipes (with photos) still show, with an offline banner instead of "App stopped". Check a grocery item with signal, then relaunch in Airplane Mode: it shows checked. (Checks made while offline aren't sent later yet.) Make a change on the web, then reopen the app after 10+ minutes or pull to refresh: the change appears. Sign out and in as another account: none of the first account's data shows. |
| **Tour keeps pantry check-offs (#172)** | Website. My kitchen → Pantry: turn on **Always check off pantry items** and add an item a planned meal uses. On Grocery, uncheck that item. Replay the tour (Settings) and finish it; replay again and Skip. The item stays unchecked both times. Also change Family portions, a Social switch and Newsletter: the item stays unchecked. Turning the pantry switch off and on still unchecks and re-checks pantry items. |
| **Quick start tour order (#24)** | iPhone, Android and web. Replay the tour (Settings or More) → Quick start: How we use AI → What do you eat? → six cards: Suggestions, Review and approve, Grocery, Weekend prep, Recipes and tips, Taste Lab. Each card has a picture (Recipes and tips shows a purple ★ tip); none mentions Apple Watch, drafts or tips fading. Change a diet, tap Next, then Skip: reopen Filters and the diet is saved. On the last card, **Start planning** closes the tour (web: lands on Plan); replay and tap **Try Taste Lab**: it opens. Back works on every step. At the largest text size, words aren't clipped. |
| **Navigation / account** | **Grocery → garlic → Plan → Grocery returns to the grocery list.** Repeat with Recipe detail and More → Settings; reselecting the active tab also returns home. Saved data stays intact. Tour pictures appear below their text; selected-tab styling stays within the bar. Household name saves and reset email sends only when tapped. |

## Before a release — not daily

- [ ] **Accessibility:** smaller phone, largest text, narrow web window, and VoiceOver. Check recipe, suggestion, Grocery, and Prep screens; no clipped names, overlap, or unreachable decisions.
- [ ] **Account access:** sign-up/sign-in/out, password reset, invite/join/leave/remove. Removed members lose shared-kitchen access but can still sign in to a solo household. Shared data matches across app and web.
- [ ] **Account / household deletion (#65):** Wrong password refused. Creator transfers ownership before leaving/deleting when members remain. Only creator/admin deletes household; every member’s account survives in a solo household. Deleted account sessions fail. Retained meal votes have no account, household, browser or session identifiers.
- [ ] **Recovery and persistence:** failed requests show readable retry guidance, including missing or unsupported API routes; pending proposals and saved edits survive restart. Verify search, share/print, and tour skip/replay.
- [ ] **Deployment:** updated API/app ship together, prep completion migration is verified, and catalog/photo paths work. Startup must not overwrite catalog recipes. Revised private instructions need explicit import.

## Tester feedback still open — not passing tests

- Add/remove confirmation should appear near the tapped control, especially the top toolbar.
- Taste Lab reportedly exits after one cycle: verify the three-plan flow. Align its design with suggestion review and consider **Save as draft** there.
- Allow password changes with the current password; email reset when it is forgotten. Confirm new-password matching and simplify the form.
- Show outstanding household invitations and allow cancellation.
- Clarify how family portions affect recipe servings; consider removing aisle reordering if it simplifies the app.
- Recovery after exhausting Taste Lab results needs to be noticeable.
- Far-future search ideas: themes such as chicken/rice, curry, beginner-friendly, date night, or unusual meals.

**Pending:** original #2 HTTP 405 trigger; smaller-phone visual verification. #24, #38, and #40 are proposals. Inline timers are deferred to the far future. Unbuilt features are tracked on GitHub issues ([TODO](TODO.md) maps them), not daily tests.

## Report a problem

Give **screen + action + expected/actual result**, platform/build, text size, and a screenshot if useful. Confusing wording or awkward layout counts as a problem.

[Archived detailed checklist and original tester notes](archive/TESTER_CHECKLIST_2026-10-09.md) — reference only, not a daily assignment.

- [ ] **Taste Lab swipe history:** open beside Edit filters, change Like ↔ Pass, reopen/reload and confirm it saved. Back returns to the previous screen; failed saves show an error and keep the original vote.

- [ ] **Guest access:** use Plan, Recipes, Grocery, Prep, Filters, and Taste Lab signed out. Reopen and confirm data remains; a second browser must have a separate kitchen. Expired login must allow guest use. Create an account and confirm guest data carries over. Sign-in warnings must be dismissible and must not block features.

## TestFlight feedback: October 10, 2026

All twelve supplied reports were submitted from version **1.0.3 (2)**. They describe that installed build, not necessarily current main. No report is discarded merely because it is old. Branch `fix/testflight-feedback-oct10` starts from main `f97b6ae`.

| Folder suffix | Report | Disposition | Issues | Branches |
|---|---|---|---|---|
| base | Other-food search closes after one choice | Fixed in this branch: retain query and results, serialize saves | #85; #110 | issue-85-custom-food-search; fix/testflight-feedback-oct10 |
| 2 | Singular/plural duplicate food results | Already addressed by merged PR #98; retest against updated server | #85 | issue-85-custom-food-search |
| 3 | Prep feedback is too large and persistent | Fixed in this branch: compact Undo bar, four-second expiry, ratings in expanded rows | #78; #104; #110 | issue-78-prep-layout; fix/testflight-feedback-oct10 |
| 4 | Purple-star tips should remain hidden | Fixed in this branch for iOS and web; source inventory retained | #103 | fix/testflight-feedback-oct10 |
| 5 | Suggestions appear unexpectedly | Fixed delayed-completion reopening; saved suggestions no longer control presentation | #109; #26 | fix/testflight-feedback-oct10 |
| 6 | Closed suggestions will not reopen | Fixed: resume pending or in-flight proposal without another request | #109 | fix/testflight-feedback-oct10 |
| 7 | Four-meal plan does not fit iPhone 16 | Improved fixed layout after PR #80: 132-point photos at standard type, servings beside Schedule; device visual retest pending | #30; #35; #110 | codex/issue-30-four-meal-plan-fit; fix/testflight-feedback-oct10 |
| 8 | Plan menu New meal plan does nothing | Presentation moved to stable app root; menu action resumes/creates review | #109; #26 | fix/testflight-feedback-oct10 |
| 9 | Ingredient photos missing | Still a production configuration issue: garlic HTTP 404, GROCERY_PHOTO_DIR unset. Sixteen mapped photos prepared with checksums on existing volume path; production approval pending | #82; #18 | fix/testflight-feedback-oct10 (audit); Railway configuration |
| 10 | Complete all / Uncheck all should be one button | Fixed in iOS and web: one action based on completion state | #110 | fix/testflight-feedback-oct10 |
| 11 | Fill remaining plan using chosen meals | Added Fill in this plan. Keep selections; rank additions using ingredient reuse; active plan unchanged until approval | #88; #109 | fix/testflight-feedback-oct10 |
| 12 | Empty Grocery/Prep should offer Create meal plan | Fixed native actions: start suggestions directly when current plan is empty; Prep keeps Back to plan for a nonempty plan | #86; #109 | fix/testflight-feedback-oct10 |

Validation: affected API and recommendation suites; iOS simulator build; web production build. The Store suggestion methods are exercised with a delayed mock API for close-before-completion, reopening, duplicate taps, and error handling. Simulator installation stalled, so four-meal fit and native interaction still need a real-device or functioning simulator retest. These source fixes are not a new TestFlight release.

Ingredient gallery preparation: 16 currently mapped files, 26,393,274 bytes, SHA-256 manifest. Planned directory `/web/public/food/ingredient-photos-2026-10-10` on existing `weekplate-volume`; existing catalog and PostgreSQL storage are untouched. Enable via `GROCERY_PHOTO_DIR` only after production approval, then verify live mapped photo URLs.
- [ ] **Download my data (#64):** Settings → Privacy → Download my data on iPhone (then Save or share) and web. The file opens as JSON with your plans, pantry, filters and ratings, and contains no `password_hash` or tokens.

### PR #111: empty-screen suggestion buttons

- On an empty plan, compare Plan, Grocery and Weekend prep: all four suggestion buttons (including the Plan menu) use the same orange capsule, visible sparkles and “New meal plan” wording.
- Tap New meal plan on Grocery and on Prep opened through More: suggestions appear directly; the originating tab/screen stays selected. Dismiss and confirm you return to that screen.
- With meals already on the plan but no prep tasks, Prep still offers Back to plan.

### Shared recipe-card typography

- Compare Recipes, Plan grid/list, suggestion review and swap results: recipe card names use the shared 15-point semibold subheadline component. Plan serving labels use 12-point Caption 1.
- Check default and accessibility text sizes; Plan/suggestion names remain fully readable, and library cards retain their existing three-line limit.

### Pantry notation in Grocery

- Pantry items have a small muted Pantry label, without a star, pill or claim about automatic check-off.
- With pantry auto-check disabled, an unchecked pantry item stays unchecked and appears in the shared grocery list. Manually checking it removes it from the shared list.


### Recipes meal strip review checks

- Open Recipes before the plan finishes loading: the strip starts at its first meal. Add another meal to that week: the strip scrolls to the newest meal. Refreshing, removing meals, or switching weeks must not jump to the end.
- On iPhone at the largest accessibility text size, check that both lines of meal names fit inside the strip and that hide/show controls remain reachable.

- Scroll the strip to the end, switch to another plan with the same meal count, and repeat with a larger plan: both start at the first meal on web and iOS. Adding a meal to the current plan still scrolls to the new meal.
- Mark a strip meal cooked: its photo fades, but its name stays as readable as uncooked meal names.

### Android review checks

- On a debug HTTPS origin with a custom port, follow internal and external links; only the configured origin stays inside Taste Lab.
- Export normally, then test a redirect response: it must fail without saving a redirected file.
- Fail the initial My kitchen preferences load, restore networking, change Family portions and reopen; the change persists.
- Grocery and My kitchen substitution actions both say **Save substitution** and save the replacement.


### Android persistence and retry checks

- Open a system photo/document picker or external browser and return: the original tab, form, and export operation remain available.
- On a slow connection, change portions 4 → 5 → 4 quickly; reopen and confirm 4. Fail a save, restore connectivity, and retry.
- Change aisle order and stores close together, then toggle grocery display settings; all three changes persist. Fail the initial aisle load and leave without editing: custom aisle names/numbers must remain unchanged.
- Pick three pantry items and fail the second save. Only the two unsaved picks stay selected; retry adds them without losing the first. Repeat for Always checked off.
- Fail placement loading, then change Have this item, Always check off, and quantity: pantry changes still persist.
- Fail a grocery Add/Edit, then retry successfully: the old error clears and the sheet closes. Auth failures show explanations rather than codes.
- Open Recipes without pulling to refresh: suggestions appear. Fail an Add/Remove or Prep action while a recipe is displayed: its error banner is visible.


## Accessibility acceptance — November 3, 2026 (local changes, no release build assigned)

Focus: forms, control names/states, keyboard reachability, contrast and large text on web,
iOS and native Android. All checks below remain manual acceptance work.

- [ ] Web keyboard: Tab through sign-in/reset, recipe creation/editing, Pantry item details,
  Stores & aisles, substitutions, household invites and feedback. Every focused control has
  a visible outline; screenshot upload opens with the keyboard and returns focus on cancel.
- [ ] In Safari on Mac, drag a screenshot onto Report a bug. Check that the preview appears,
  the text stays in place, and the screenshot arrives with the report in the admin Inbox.
- [ ] Web screen reader: fields announce their purpose after typing. Recipe instructions,
  prep toggles, amounts and move actions identify the step. Clicking a visible field label
  focuses its field. Failed sign-in/reset/save errors and successful reset messages announce.
- [ ] iOS VoiceOver: recipe URL, source, ingredients, each numbered instruction, recipe report
  and bug/idea details announce their purpose. Like/dislike buttons announce selection and
  remain reachable at largest Dynamic Type, with Reduce Motion enabled.
- [ ] Android TalkBack: check sign-in, recipe forms, Pantry, Grocery and Settings. Fields retain
  labels after entry; passwords remain masked. Each switch is one focus stop announcing its
  label and on/off state. Double-tap and touch on either label or switch toggle exactly once.
- [ ] Android: buttons announce their role; segmented controls announce selection. Errors
  announce without moving focus. Cooked meals keep readable names, servings and controls;
  the cooked action identifies the recipe. Test maximum font/display scaling on a small phone
  for wrapped labels, reachable actions and keyboard overlap.
- [ ] Web: repeat forms at 200% zoom and phone width; enlarged rating and step-move targets
  do not overlap adjacent controls. Check high-contrast/forced-colors mode with keyboard focus.


### Ingredient identity and household privacy (#178)
- [ ] Add Green Onion / green onions to Pantry and Grocery: one catalog name is used.
- [ ] Set its store and aisle, then rebuild groceries and restart: the assignment stays.
- [ ] Add a custom item with extra spaces/capitalization: its normalized name appears in
  your Pantry/Grocery list but does not appear in another household's catalog/search.
- [ ] Rename a grocery item and set its aisle: another household still sees the original
  shared ingredient and retains its own aisle/store settings.

- [ ] Before live cleanup: review the dry-run report and backup destination; resolve
  any conflicting alias placements/metadata. After approved cleanup, confirm recipes,
  pantry amounts/check-offs, grocery renames and each household's placements survived.


## Kitchen-tested recipe status
- On web as admin, toggle Kitchen-tested directly on a recipe card and list row. Refresh to confirm it persists; unmark to undo. Confirm photo count and files stay unchanged.
- On web, iOS and Android as an ordinary user, compare the same marked recipe: one aubergine seal/check label beside cook time below its title; no status overlay on photos. Unmarked recipes show only cook time.
- Open the recipe on each client: tap the one Kitchen-tested chip under the title. Check the explanation sheet, Done, back/Escape and drag dismissal as applicable; repeat with large text and a screen reader.
- Use the Kitchen-tested filter. Check that photo credits/paging still work and native apps have no catalog-admin controls.
