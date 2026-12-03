import { Copy } from "./Copy.js";
import { api } from "./api.js";
import { CrashNotice, ErrorBoundary } from "./ErrorBoundary.jsx";
import { Icon } from "./icons.jsx";
import { ADMIN_PAGES, go, inboxCount } from "./nav.js";
import { About } from "./pages/About.jsx";
import { AcceptInvite } from "./pages/AcceptInvite.jsx";
import { Auth } from "./pages/Auth.jsx";
import { Grocery } from "./pages/Grocery.jsx";
import { IngredientCatalog } from "./pages/IngredientCatalog.jsx";
import { IngredientReview } from "./pages/IngredientReview.jsx";
import { RecipeFlags } from "./pages/RecipeFlags.jsx";
import { Feedback } from "./pages/Feedback.jsx";
import { Kitchen } from "./pages/Kitchen.jsx";
import { More } from "./pages/More.jsx";
import { NewRecipe } from "./pages/NewRecipe.jsx";
import { Plan } from "./pages/Plan.jsx";
import { Privacy } from "./pages/Privacy.jsx";
import { Support } from "./pages/Support.jsx";
import { Prep } from "./pages/Prep.jsx";
import { Recipe } from "./pages/Recipe.jsx";
import { Recipes } from "./pages/Recipes.jsx";
import { ResetPassword } from "./pages/ResetPassword.jsx";
import { VerifyEmail } from "./pages/VerifyEmail.jsx";
import { AccountSecurity, AdminHub, emailNudge, Filters, Newsletter, Settings, Social } from "./pages/Settings.jsx";
import { TasteLab } from "./pages/TasteLab.jsx";
import { Notice } from "./Notice.jsx";
import { PrivacyAgreement } from "./PrivacyAgreement.jsx";
import { Tour, WhatsNew } from "./Tour.jsx";
import { useWeek } from "./week.jsx";
import { PULL_DISTANCE, usePullToRefresh } from "./pullRefresh.js";
import { useEffect, useRef, useState } from "react";

function parsePath(pathname) {
  const parts = pathname.replace(/\/+$/, "").split("/").filter(Boolean);
  if (parts.length === 0) return { page: "plan" };
  if (parts[0] === "login") return { page: "login" };
  if (parts[0] === "about") return { page: "about" };
  if (parts[0] === "privacy") return { page: "privacy" };
  if (parts[0] === "support") return { page: "support" };
  if (parts[0] === "join" && parts[1]) return { page: "join", token: parts[1] };
  if (parts[0] === "reset" && parts[1]) return { page: "reset", token: parts[1] };
  if (parts[0] === "verify" && parts[1]) return { page: "verify", token: parts[1] };
  if (parts[0] === "recipes" && parts[1] === "new") return { page: "new-recipe" };
  if (parts[0] === "recipes" && parts[1]) return { page: "recipe", id: Number(parts[1]) };
  if (parts[0] === "recipes") return { page: "recipes" };
  if (parts[0] === "grocery") return { page: "grocery" };
  if (parts[0] === "prep") return { page: "prep" };
  if (parts[0] === "more") return { page: "more" };
  if (parts[0] === "settings") {
    if (parts[1] === "ingredient-catalog") return { page: parts[2] === "review" ? "ingredient-review" : "ingredient-catalog" };
    if (parts[1] === "ingredients") return { page: "ingredient-review" };
    if (parts[1] === "recipe-flags") return { page: "recipe-flags" };
    // The bugs inbox moved into the admin Inbox.
    if (parts[1] === "feedback-inbox") {
      window.location.replace("/admin/inbox");
      return { page: "settings" };
    }
    if (parts[1] === "feedback") return { page: "feedback" };
    if (parts[1] === "tastelab") return { page: "taste-lab" };
    if (parts[1] === "filters") return { page: "filters" };
    if (parts[1] === "social") return { page: "social" };
    if (parts[1] === "newsletter") return { page: "newsletter" };
    if (parts[1] === "account") return { page: "account-security" };
    if (parts[1] === "admin") return { page: "admin" };
    return { page: "settings" };
  }
  if (parts[0] === "kitchen") {
    if (parts[1] === "pantry" && parts[2] === "add") return { page: "kitchen", view: "pantry-add" };
    if (parts[1] === "pantry") return { page: "kitchen", view: "pantry" };
    if (parts[1] === "always-checked" || parts[1] === "never-shop") {
      return { page: "kitchen", view: "always-checked" };
    }
    if (parts[1] === "overrides") return { page: "kitchen", view: "overrides" };
    if (parts[1] === "stores") return { page: "kitchen", view: "stores" };
    if (parts[1] === "aisles") return { page: "kitchen", view: "aisles" };
    if (parts[1] === "templates") return { page: "kitchen", view: "templates" };
    return { page: "kitchen", view: "hub" };
  }
  return { page: "plan" };
}

function isOn(page, key) {
  if (key === "recipes") return page === "recipes" || page === "recipe" || page === "new-recipe";
  if (key === "kitchen") return page === "kitchen";
  if (key === "settings") {
    return (
      page === "settings" ||
      page === "filters" ||
      page === "social" ||
      page === "newsletter" ||
      page === "taste-lab"
    );
  }
  if (key === "more-tab") {
    return (
      page === "more" ||
      page === "settings" ||
      page === "filters" ||
      page === "social" ||
      page === "newsletter" ||
      page === "account-security" ||
      page === "ingredient-catalog" ||
      page === "ingredient-review" ||
      page === "recipe-flags" ||
      page === "feedback" ||
      page === "admin" ||
      page === "taste-lab" ||
      page === "kitchen" ||
      page === "prep" ||
      page === "about"
    );
  }
  return page === key;
}

function NavLink({ href, navKey, label, icon, page, count, className = "" }) {
  return (
    <a
      href={href}
      aria-current={isOn(page, navKey) ? "page" : undefined}
      className={`nav-link${isOn(page, navKey) ? " is-on" : ""}${className ? ` ${className}` : ""}`}
      onClick={(e) => {
        e.preventDefault();
        go(href);
        window.dispatchEvent(new Event("dinnerdesk-tab-root"));
      }}
    >
      {icon ? <Icon name={icon} /> : null}
      <span>{label}</span>
      {count ? <span className="nav-count" aria-label={`${count} items`}>{count}</span> : null}
    </a>
  );
}

const ADMIN_OPEN_KEY = "dinnerdesk-admin-nav-open";

// One "Admin" item in the sidebar; every admin page sits under it.
function AdminNav({ page }) {
  const section = page === "ingredient-review" ? "ingredient-catalog" : page;
  const here = page === "admin" || ADMIN_PAGES.some(([, , key]) => key === section);
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(ADMIN_OPEN_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [waiting, setWaiting] = useState(0);
  useEffect(() => {
    inboxCount().then(setWaiting);
  }, [page]);
  const shown = open || here;
  const toggle = () => {
    const next = !shown;
    setOpen(next);
    try {
      localStorage.setItem(ADMIN_OPEN_KEY, next ? "1" : "0");
    } catch {}
  };
  return (
    <>
      <button type="button" className="nav-link admin-toggle" aria-expanded={shown} onClick={toggle}>
        <Icon name="admin" />
        <span>Admin</span>
        {waiting && !shown ? <span className="nav-count" aria-label={`${waiting} new in the inbox`}>{waiting}</span> : null}
      </button>
      {shown && (
        <div className="admin-links">
          {ADMIN_PAGES.map(([href, label, key]) => (
            <a
              key={href}
              href={href}
              aria-current={key && section === key ? "page" : undefined}
              className={`nav-link quiet${key && section === key ? " is-on" : ""}`}
              onClick={key ? (e) => {
                e.preventDefault();
                go(href);
              } : undefined}
            >
              {label}
              {href === "/admin/inbox" && waiting ? <span className="nav-count" aria-label={`${waiting} new`}>{waiting}</span> : null}
            </a>
          ))}
        </div>
      )}
    </>
  );
}

export function App() {
  const [tabRootVersion, setTabRootVersion] = useState(0);
  useEffect(() => {
    function onPointerDown(event) {
      const active = document.activeElement;
      if (!active || !active.matches("input, textarea")) return;
      if (event.target.closest("input, textarea, select, button, a, label")) return;
      active.blur();
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, []);
  useEffect(() => {
    const reset = () => setTabRootVersion((value) => value + 1);
    window.addEventListener("dinnerdesk-tab-root", reset);
    return () => window.removeEventListener("dinnerdesk-tab-root", reset);
  }, []);
  const [route, setRoute] = useState(() => parsePath(window.location.pathname));
  const [tasteHome, setTasteHome] = useState(true);
  const [authStatus, setAuthStatus] = useState(null);
  const [fatalError, setFatalError] = useState("");
  const [guestNoticeDismissed, setGuestNoticeDismissed] = useState(false);
  const [emailNoticeDismissed, setEmailNoticeDismissed] = useState(false);
  const week = useWeek();
  const mealCount = week?.plan?.slots?.length || 0;
  // Items left to buy, for the sidebar. Grocery sends its own count as you check things off.
  const [groceryCount, setGroceryCount] = useState(0);
  const pull = usePullToRefresh();

  useEffect(() => {
    const fail = (event) => {
      if (event.reason?.name === "AbortError") return;
      const message = event.detail || event.reason?.message || event.error?.message || event.message
        || "Unexpected application error";
      // Anything the boundary below didn't catch: a listener, a timer, a rejected promise.
      api.reportCrash({ message, stack: String(event.error?.stack || event.reason?.stack || ""), screen: window.location.pathname });
      setFatalError(message);
    };
    window.addEventListener("dinnerdesk-failure", fail);
    window.addEventListener("unhandledrejection", fail);
    window.addEventListener("error", fail);
    return () => {
      window.removeEventListener("dinnerdesk-failure", fail);
      window.removeEventListener("unhandledrejection", fail);
      window.removeEventListener("error", fail);
    };
  }, []);

  useEffect(() => {
    api.auth
      .status()
      .then(setAuthStatus)
      .catch((e) => setFatalError(e.message));
  }, []);

  useEffect(() => {
    const onPop = () => setRoute(parsePath(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    const onMsg = (e) => {
      if (e.data?.type === "taste-lab") setTasteHome(Boolean(e.data.home));
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, []);

  const page = route.page;
  const admin = Boolean(authStatus && authStatus.admin);

  useEffect(() => {
    const onCount = (e) => setGroceryCount(e.detail);
    window.addEventListener("dinnerdesk-grocery-count", onCount);
    return () => window.removeEventListener("dinnerdesk-grocery-count", onCount);
  }, []);

  // Signing in (a password reset, an invite, the login page) can switch household. The week
  // was loaded for the old one, so reload it; otherwise later calls use a plan id that isn't
  // this household's, the server answers 404, and the app stopped after a password reset.
  const householdId = authStatus?.household_id;
  const loadedHousehold = useRef(undefined);
  useEffect(() => {
    if (householdId === undefined) return;
    if (loadedHousehold.current !== undefined && loadedHousehold.current !== householdId) {
      week?.load().catch((e) => week.toast(e.message));
    }
    loadedHousehold.current = householdId;
  }, [householdId]);

  useEffect(() => {
    if (!authStatus || page === "grocery" || !week?.plan?.id) return;
    api.grocery(week.plan.id)
      .then((data) => setGroceryCount(data.lines.filter((l) => !l.checked && !l.never_shop).length))
      // Only the sidebar badge depends on this; a miss shouldn't stop the whole app.
      // Keep the last known count rather than claiming nothing is left.
      .catch(() => {});
  }, [authStatus, page, week?.plan]);

  function refreshAuth() {
    api.auth
      .status()
      .then(setAuthStatus)
      .catch((e) => setFatalError(e.message));
  }

  useEffect(() => {
    if (page !== "taste-lab") setTasteHome(true);
  }, [page]);

  useEffect(() => {
    // Wait for the auth status: until it loads, nobody looks like an admin.
    if (authStatus !== null && !admin && (page === "ingredient-catalog" || page === "ingredient-review" || page === "recipe-flags" || page === "admin")) {
      go("/settings");
    }
  }, [authStatus, admin, page]);

  if (page === "privacy") return <Privacy />;
  if (page === "support") return <Support />;

  // The message stays out of the markup on purpose: it means nothing to a cook, it can carry
  // internals, and it travels in screenshots. The Inbox has it (#357).
  if (fatalError) return <CrashNotice onRetry={() => setFatalError("")} />;

  if (authStatus === null) {
    return <div className="app is-auth" />;
  }

  if (page === "join") {
    return (
      <AcceptInvite
        token={route.token}
        onAuthed={() => {
          refreshAuth();
          go("/settings/account");
        }}
      />
    );
  }

  if (page === "verify") {
    return (
      <VerifyEmail
        token={route.token}
        onDone={() => {
          refreshAuth();
          go("/settings/account");
        }}
      />
    );
  }

  if (page === "reset") {
    return (
      <ResetPassword
        token={route.token}
        onAuthed={() => {
          refreshAuth();
          go("/");
        }}
      />
    );
  }

  if (page === "login") {
    return (
      <Auth
        onAuthed={() => {
          refreshAuth();
          go("/settings/account");
        }}
      />
    );
  }

  // First open, or the privacy summary changed: the kitchen is already on the server, so
  // agree before using it. The app stays visible underneath, faded and inert.
  // An older server that doesn't send privacy_agreed never blocks.
  const privacyGate = authStatus.privacy_agreed === false;

  return (
    <>
    <div className={`${page === "taste-lab" && !tasteHome ? "app is-taste" : "app"}${privacyGate ? " is-privacy-gated" : ""}`} aria-hidden={privacyGate || undefined}>
      <aside className="sidebar">
        <div className="brand">{Copy.text("app.name")}</div>
        <nav className="side-nav">
          <NavLink href="/" navKey="plan" label="Plan" icon="plan" page={page} count={mealCount} />
          <NavLink href="/recipes" navKey="recipes" label="Recipes" icon="recipes" page={page} />
          <NavLink href="/grocery" navKey="grocery" label="Grocery" icon="grocery" page={page} count={groceryCount} />
          <NavLink href="/prep" navKey="prep" label="Prep" icon="prep" page={page} />
          <NavLink href="/kitchen" navKey="kitchen" label="My kitchen" icon="kitchen" page={page} />
          <div className="nav-divider" />
          <NavLink href="/settings/account" navKey="account-security" label="Account & security" icon="settings" page={page} />
          <NavLink href="/settings/feedback" navKey="feedback" label={Copy.text("ui.report.a.bug")} icon="flag" page={page} />
          <NavLink href="/settings" navKey="settings" label="Settings" icon="settings" page={page} />
          <NavLink href="/about" navKey="about" label="About" icon="about" page={page} />
          {admin && <AdminNav page={page} />}
        </nav>
      </aside>
      <div className="main" key={tabRootVersion}>
        {!privacyGate && !authStatus.authenticated && !guestNoticeDismissed && <Notice onDismiss={() => setGuestNoticeDismissed(true)}>Using a guest kitchen. Clearing browser data can lose access. <a href="/login">Sign in or create an account</a> to protect your data.</Notice>}
        {emailNudge(authStatus) && !emailNoticeDismissed && page !== "account-security" && <Notice onDismiss={() => setEmailNoticeDismissed(true)}>
          {authStatus.has_email || authStatus.recovery_email ? Copy.text("ui.your.email.isnt.verified.yet") : "Your account has no email, so a forgotten password can't be reset."}{" "}
          <a href="/settings/account" onClick={(e) => { e.preventDefault(); go("/settings/account"); }}>{authStatus.has_email || authStatus.recovery_email ? "Verify email" : "Add email"}</a>
        </Notice>}
        <WhatsNew />
        <ErrorBoundary key={page}>
        {page === "plan" && <Plan />}
        {page === "recipes" && <Recipes admin={admin} />}
        {page === "recipe" && <Recipe id={route.id} />}
        {page === "new-recipe" && <NewRecipe />}
        {page === "grocery" && <Grocery />}
        {page === "prep" && <Prep />}
        {page === "kitchen" && <Kitchen view={route.view || "hub"} />}
        {page === "more" && <More />}
        {page === "about" && <About />}
        {page === "settings" && <Settings />}
        {page === "account-security" && <AccountSecurity />}
        {page === "ingredient-catalog" && admin && <IngredientCatalog />}
        {page === "ingredient-review" && admin && <IngredientReview />}
        {page === "recipe-flags" && admin && <RecipeFlags />}
        {page === "admin" && admin && <AdminHub />}
        {page === "feedback" && <Feedback />}
        {page === "taste-lab" && <TasteLab />}
        {page === "filters" && <Filters />}
        {page === "social" && <Social />}
        {page === "newsletter" && <Newsletter />}
        </ErrorBoundary>
      </div>
      <nav className="tabbar" aria-label="Primary">
        <NavLink href="/" navKey="plan" label="Plan" icon="plan" page={page} count={mealCount} />
        <NavLink href="/recipes" navKey="recipes" label="Recipes" icon="recipes" page={page} />
        <NavLink href="/grocery" navKey="grocery" label="Grocery" icon="grocery" page={page} count={groceryCount} />
        <NavLink href="/prep" navKey="prep" label="Prep" icon="prep" page={page} className="optional-prep" />
        <NavLink href="/more" navKey="more-tab" label="More" icon="settings" page={page} />
      </nav>
      {pull > 0 && (
        <div className="pull-hint" style={{ transform: `translate(-50%, ${pull / 2}px)` }} aria-hidden="true">
          {pull >= PULL_DISTANCE ? "Release to refresh" : "Pull to refresh"}
        </div>
      )}
      <Tour />
    </div>
    {privacyGate && <PrivacyAgreement signedIn={authStatus.authenticated} onAgreed={refreshAuth} />}
    </>
  );
}
