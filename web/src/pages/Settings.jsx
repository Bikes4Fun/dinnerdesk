import { useJoinReview } from "./JoinReview.jsx";
import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Copy } from "../Copy.js";
import { ADMIN_PAGES, go, inboxCount } from "../nav.js";
import { ALLERGENS, AVOIDS, CUISINES, DIETS, PROTEINS, WHO, TIMES, DIET_LABELS, FilterOptions, cleanDiets, otherWords, toggleAvoid, toggleDiet } from "../diet.js";
import { Tip } from "../Tip.jsx";
import { PasswordField } from "../PasswordField.jsx";

function Back() {
  return (
    <button type="button" className="icon-btn mob-back" onClick={() => go("/more")} aria-label="Back">
      ←
    </button>
  );
}

function Link({ href, children, extra, onClick }) {
  return (
    <button type="button" className="list-link" onClick={onClick || (() => go(href))}>
      {children}
      {extra ? <em>{extra}</em> : null}
    </button>
  );
}

/** Why a signed-in account should verify (or add) an email, or "" when it's verified. */
export function emailNudge(status) {
  if (!status || !status.authenticated || status.email_verified) return "";
  return status.has_email || status.recovery_email
    ? Copy.text("ui.your.email.isnt.verified.yet")
    : "Your account has no email, so a forgotten password can't be reset.";
}

export function Settings() {
  const [admin, setAdmin] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.auth
      .status()
      .then((s) => setAdmin(Boolean(s.admin)))
      .catch((e) => setErr(e.message));
  }, []);

  // Matches iOS nested Settings; web-only extras (Social, Newsletter, Admin) stay below.
  return (
    <section className="screen">
      <header className="top">
        <Back />
        <h1>Settings</h1>
      </header>
      <div className="scroll pad">
        {err && <p className="banner err" role="alert">{err}</p>}
        <Link href="/support">Help &amp; support</Link>
        <Link
          onClick={() => {
            window.dispatchEvent(new Event("dinnerdesk-tour"));
          }}
        >
          Quick start tour
        </Link>
        <a className="list-link" href="https://x.com/DinnerDesk" target="_blank" rel="noopener noreferrer">
          Twitter
          <em>@DinnerDesk</em>
        </a>
        <Link href="/settings/social">Social</Link>
        <Link href="/settings/newsletter">Email newsletter</Link>
        {admin ? <Link href="/settings/admin">Admin</Link> : null}
        <label className="block-label">About recipes &amp; photos</label>
      </div>
    </section>
  );
}

/** Every admin page in one list, for screens without the sidebar. */
export function AdminHub() {
  const [waiting, setWaiting] = useState(0);
  useEffect(() => {
    inboxCount().then(setWaiting);
  }, []);
  return (
    <section className="screen">
      <header className="top sub">
        <button type="button" className="icon-btn" onClick={() => go("/settings")} aria-label="Back">
          ←
        </button>
        <h1>Admin</h1>
        <span />
      </header>
      <div className="scroll pad">
        {ADMIN_PAGES.map(([href, label, key]) =>
          key ? (
            <Link key={href} href={href}>{label}</Link>
          ) : (
            <a key={href} className="list-link" href={href}>
              {label}
              {href === "/admin/inbox" && waiting ? <em>{waiting} new</em> : null}
            </a>
          ),
        )}
      </div>
    </section>
  );
}

// Same labels as Taste Lab's Filters screen.

/** Chips for a list plus an Other box for words not on it. Saves the whole list. */
function FoodFilterPicker({ label, selected, onAdd, onRemove, query, onQuery, skip = [], quietEmpty = false, placeholder, dashed = false, presets = [] }) {
  const [ownQuery, setOwnQuery] = useState("");
  const q = query ?? ownQuery;
  const setQ = onQuery ?? setOwnQuery;
  const [matches, setMatches] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setMatches([]);
    setError("");
    setLoading(Boolean(q.trim()));
    if (!q.trim()) return;
    const timer = setTimeout(() => api.filterItems(q)
      .then((box) => { if (active) setMatches(box.items.map((item) => item.name)); })
      .catch(() => { if (active) setError(Copy.text("ui.couldnt.search.foods.please.try")); })
      .finally(() => { if (active) setLoading(false); }), 250);
    return () => { active = false; clearTimeout(timer); };
  }, [q]);
  const controlled = query != null;
  const presetHits = presets.filter((name) => q.trim() && name.toLowerCase().includes(q.trim().toLowerCase()) && !selected.includes(name));
  return <div className="filter-food-picker">
    {!controlled && !dashed && <div className="chip-row wrap">{selected.map((name) => <button type="button" className="chip is-on" key={name} aria-label={`Remove ${name}`} onClick={() => onRemove(name)}>{name} ×</button>)}</div>}
    {!controlled && <label><input className={dashed ? "filter-search" : "field"} aria-label={`Search ${label.toLowerCase()}`} placeholder={placeholder || "Search foods, e.g. bell peppers or ground"} value={q} onChange={(event) => setQ(event.target.value)} /></label>}
    {loading && <p role="status">Searching…</p>}
    {error && <p role="alert">{error}</p>}
    {presetHits.length > 0 && <div className="chip-row wrap filter-chips">{presetHits.map((name) => <button type="button" className="filter-choice" key={name} onClick={() => { onAdd(name); setQ(""); }}>+ {name}</button>)}</div>}
    {/* Matches as chips (#85): tap one to add it. */}
    <div className="chip-row wrap filter-food-results">{matches.filter((name) => !selected.includes(name) && !skip.includes(name.toLowerCase())).map((name) => <button type="button" className="chip" key={name} aria-label={`Add ${name}`} onClick={() => { onAdd(name); setQ(""); }}>+ {name}</button>)}</div>
    {!quietEmpty && !loading && !error && q.trim() && !matches.length && <p role="status">{Copy.text("ui.no.matching.foods.try.another")}</p>}
  </div>;
}

function ChoiceBlock({ label, items, saved, onChange, otherLabel, compact }) {
  const custom = otherWords(saved, items);
  const [open, setOpen] = useState(custom.length > 0);
  const [query, setQuery] = useState("");
  useEffect(() => { if (custom.length) setOpen(true); }, [custom.join("\u001f")]);
  if (compact) {
    const q = query.trim().toLowerCase();
    const presets = items
      .map((item) => (Array.isArray(item) ? item : [item, item]))
      .filter(([id, text]) => q && text.toLowerCase().includes(q) && !saved.includes(id));
    return (
      <>
        {label && <h3 className="block-label">{label}</h3>}
        <div className="chip-row wrap filter-chips">
          {saved.map((id) => {
            const named = items.find((item) => (Array.isArray(item) ? item[0] : item) === id);
            const text = Array.isArray(named) ? named[1] : id;
            return (
              <button key={id} type="button" className="chip is-on" aria-label={`Remove ${text}`} onClick={() => onChange(saved.filter((word) => word !== id))}>
                {text} ×
              </button>
            );
          })}
        </div>
        <label>
          <input className="field" aria-label={`Search ${label.toLowerCase()}`} placeholder="Search foods" value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        {presets.length > 0 && (
          <div className="chip-row wrap filter-chips">
            {presets.map(([id, text]) => (
              <button key={id} type="button" className="chip" aria-label={`Add ${text}`} onClick={() => { onChange([...saved, id]); setQuery(""); }}>+ {text}</button>
            ))}
          </div>
        )}
        {q && <FoodFilterPicker label={otherLabel} selected={custom} query={query} onQuery={setQuery} skip={items.map((item) => (Array.isArray(item) ? item[0] : item))} quietEmpty={presets.length > 0} onAdd={(name) => onChange([...new Set([...saved, name])])} onRemove={(name) => onChange(saved.filter((word) => word !== name))} />}
      </>
    );
  }
  return (
    <>
      {label && <h3 className="block-label">{label}</h3>}
      <div className="chip-row wrap filter-chips">
        <button type="button" className={`chip${saved.length ? "" : " is-on"}`} aria-pressed={!saved.length} onClick={() => { setOpen(false); onChange([]); }}>
          None
        </button>
        {items.map((item) => {
          const [id, text] = Array.isArray(item) ? item : [item, item];
          const on = saved.includes(id);
          return (
            <button key={id} type="button" className={`chip${on ? " is-on" : ""}`} aria-pressed={on} onClick={() => onChange(toggleAvoid(saved, id))}>
              {text}
            </button>
          );
        })}
        <button type="button" className={`chip${open ? " is-on" : ""}`} aria-expanded={open} onClick={() => setOpen(!open)}>
          Other
        </button>
      </div>
      {open && <FoodFilterPicker label={otherLabel} selected={custom} onAdd={(name) => onChange([...new Set([...saved, name])])} onRemove={(name) => onChange(saved.filter((word) => word !== name))} />}

    </>
  );
}

/** "Missing a filter?" at the bottom of Filters, like the iPhone: sends a feature request. */
function MissingFilter() {
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState("");

  async function send() {
    setSending(true);
    setErr("");
    try {
      await api.sendFeedback("feature", note.trim(), [], "filters");
      setNote("");
      setSent(true);
    } catch (e) {
      setErr(e.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="missing-filter" aria-labelledby="missing-filter-title">
      <h2 id="missing-filter-title">{Copy.text("ui.missing.a.filter")}</h2>
      <p className="help">{Copy.text("ui.tell.us.what.youd.like")}</p>
      <textarea aria-label={Copy.text("ui.filter.suggestion")} rows={2} maxLength={1000} value={note}
        placeholder="e.g. low sodium, no pork, more one-pan meals"
        onChange={(e) => { setNote(e.target.value); setSent(false); }} />
      {err && <p role="alert" className="banner err">{err}</p>}
      {sent && <p role="status" className="muted">✓ Thanks! We got it.</p>}
      <button type="button" className="pill pill-primary" disabled={!note.trim() || sending} onClick={send}>
        {sending ? "Sending…" : Copy.text("ui.send.suggestion")}
      </button>
    </section>
  );
}

export function Filters() {
  const [diets, setDiets] = useState(["omnivore"]);
  const [allergens, setAllergens] = useState([]);
  const [avoids, setAvoids] = useState([]);
  const [time, setTime] = useState("any");
  const [who, setWho] = useState([]);
  const [cuisines, setCuisines] = useState([]);
  const [proteinMore, setProteinMore] = useState([]);
  const [proteinLess, setProteinLess] = useState([]);
  const [err, setErr] = useState("");
  const [saveState, setSaveState] = useState(""); // "", "saving", "saved" (#85)
  const [open, setOpen] = useState("");
  const saves = useRef(0);

  useEffect(() => {
    api
      .household()
      .then((hh) => {
        const f = hh.prefs?.filters || {};
        if (Array.isArray(f.diets)) setDiets(cleanDiets(f.diets));
        if (Array.isArray(f.allergens)) setAllergens(f.allergens);
        if (Array.isArray(f.avoids)) setAvoids(f.avoids);
        if (f.time) setTime(f.time);
        if (Array.isArray(f.who)) setWho(f.who);
        if (Array.isArray(f.cuisines)) setCuisines(f.cuisines);
        if (Array.isArray(f.protein_more)) setProteinMore(f.protein_more);
        if (Array.isArray(f.protein_less)) setProteinLess(f.protein_less);
      })
      .catch((e) => setErr(e.message));
  }, []);

  // The server merges filters, so send only what changed.
  async function setFilter(patch) {
    if ("diets" in patch) setDiets(patch.diets);
    if ("allergens" in patch) setAllergens(patch.allergens);
    if ("avoids" in patch) setAvoids(patch.avoids);
    if ("time" in patch) setTime(patch.time);
    if ("who" in patch) setWho(patch.who);
    if ("cuisines" in patch) setCuisines(patch.cuisines);
    if ("protein_more" in patch) setProteinMore(patch.protein_more);
    if ("protein_less" in patch) setProteinLess(patch.protein_less);
    const mine = ++saves.current;
    setSaveState("saving");
    try {
      await api.putHousehold({ prefs: { filters: patch } });
      setErr("");
      if (mine === saves.current) {
        setSaveState("saved");
        setTimeout(() => { if (mine === saves.current) setSaveState(""); }, 2000);
      }
    } catch (e) {
      if (mine === saves.current) setSaveState("");
      setErr(e.message);
    }
  }

  const showProteins = FilterOptions.proteinsFor(diets).length > 0;
  const commonAvoids = AVOIDS.slice(0, 6);
  const avoidLabel = (id) => id.replace(/\b\w/g, (c) => c.toUpperCase());
  const proteinChoices = FilterOptions.proteinsFor(diets);
  const filterCount = (diets.length === 1 && diets[0] === "omnivore" ? 0 : 1)
    + allergens.length + avoids.length + who.length + cuisines.length
    + proteinMore.length + proteinLess.length + (time === "any" ? 0 : 1);
  // Clearing every filter can't be undone, so it asks first (it was too easy to bump).
  function reset() {
    if (!filterCount || !window.confirm("Clear all filters? Your diet, allergies, and preferences will go back to the defaults.")) return;
    setFilter({
      diets: ["omnivore"], allergens: [], avoids: [], time: "any",
      who: [], cuisines: [], protein_more: [], protein_less: [],
    });
  }
  function choice(label, on, pick) {
    return <button type="button" className={`filter-choice${on ? " is-on" : ""}`} aria-pressed={on} onClick={pick}>{label}</button>;
  }

  return (
    <section className="screen filters-screen">
      <header className="top sub">
        <button type="button" className="icon-btn" onClick={() => go("/kitchen")} aria-label="Back">
          ←
        </button>
        <h1>Filters</h1>
        <span className="save-state" role="status" aria-live="polite">{saveState === "saving" ? "Saving…" : saveState === "saved" ? "✓ Saved" : ""}</span>
      </header>
      <div className="scroll pad filters-body">
        {err && <p className="banner err">{err}</p>}
        <div className="filters-card">
          <div className="filters-kicker">
            <span className="filters-badge hide">{Copy.text("ui.hides.meals")}</span>
            <span>{Copy.text("ui.strict.never.shown")}</span>
          </div>
          <h2>Diet</h2>
          <div className="chip-row wrap filter-chips">
            {DIETS.map((d) => choice(DIET_LABELS[d] || d, diets.includes(d), () => setFilter({ diets: toggleDiet(diets, d) })))}
          </div>
          <h2>Allergies</h2>
          <div className="chip-row wrap filter-chips">
            {ALLERGENS.map(([id, text]) => choice(text, allergens.includes(id), () => setFilter({ allergens: allergens.includes(id) ? allergens.filter((a) => a !== id) : [...allergens, id] })))}
            {allergens.filter((id) => !ALLERGENS.some(([key]) => key === id)).map((id) => choice(`${id} ×`, true, () => setFilter({ allergens: allergens.filter((a) => a !== id) })))}
            {choice("Other", open === "allergies", () => setOpen(open === "allergies" ? "" : "allergies"))}
          </div>
          {open === "allergies" && <FoodFilterPicker label={Copy.text("ui.other.allergies")} selected={allergens.filter((id) => !ALLERGENS.some(([key]) => key === id))} onAdd={(name) => setFilter({ allergens: [...new Set([...allergens, name])] })} onRemove={(name) => setFilter({ allergens: allergens.filter((a) => a !== name) })} />}
        </div>
        <div className="filters-card">
          <div className="filters-kicker">
            <span className="filters-badge">{Copy.text("ui.shows.fewer")}</span>
            <span>{Copy.text("ui.suggested.less.often.you.can")}</span>
          </div>
          <h2>Dislikes</h2>
          <div className="chip-row wrap filter-chips">
            {commonAvoids.map((id) => choice(avoidLabel(id), avoids.includes(id), () => setFilter({ avoids: avoids.includes(id) ? avoids.filter((a) => a !== id) : [...avoids, id] })))}
            {avoids.filter((id) => !commonAvoids.includes(id)).map((id) => choice(`${avoidLabel(id)} ×`, true, () => setFilter({ avoids: avoids.filter((a) => a !== id) })))}
            {choice("Other", open === "avoids", () => setOpen(open === "avoids" ? "" : "avoids"))}
          </div>
          {open === "avoids" && <FoodFilterPicker label={Copy.text("ui.other.dislikes")} selected={avoids.filter((id) => !AVOIDS.includes(id))} presets={AVOIDS.slice(6).filter((id) => !avoids.includes(id))} skip={[...commonAvoids, ...avoids]} onAdd={(name) => setFilter({ avoids: [...new Set([...avoids, name])] })} onRemove={(name) => setFilter({ avoids: avoids.filter((a) => a !== name) })} />}
        </div>
        <div className="filters-soft">
          <div className="filters-kicker">
            <span className="filters-badge">{Copy.text("ui.shapes.suggestions")}</span>
            <span>{Copy.text("ui.show.me.more.of.these")}</span>
          </div>
          <h2>{Copy.text("ui.who.its.for")}</h2>
          <div className="chip-row wrap filter-chips">
            {WHO.map(([id, text]) => choice(text, who.includes(id), () => setFilter({ who: who.includes(id) ? who.filter((w) => w !== id) : [...who, id] })))}
          </div>
          {showProteins && <>
            <h2>Proteins</h2>
            <div className="filter-tiles">
              {proteinChoices.map(([id, text]) => {
                const more = proteinMore.includes(id);
                const less = proteinLess.includes(id);
                const label = more ? `More ${text.toLowerCase()}` : less ? `Less ${text.toLowerCase()}` : text;
                return (
                  <button key={id} type="button" className={`filter-tile${more || less ? " is-on" : ""}`} aria-pressed={more || less} onClick={() => setFilter(more ? { protein_more: proteinMore.filter((p) => p !== id), protein_less: [...proteinLess, id] } : less ? { protein_less: proteinLess.filter((p) => p !== id) } : { protein_more: [...proteinMore, id], protein_less: proteinLess.filter((p) => p !== id) })}>
                    <span>{label}</span>
                    <span className="filter-check" aria-hidden="true">✓</span>
                  </button>
                );
              })}
            </div>
          </>}
          <h2>Cuisines</h2>
          <div className="chip-row wrap filter-chips">
            {CUISINES.map(([id, text]) => choice(text, cuisines.includes(id), () => setFilter({ cuisines: cuisines.includes(id) ? cuisines.filter((c) => c !== id) : [...cuisines, id] })))}
          </div>
          <h2>{Copy.text("ui.cook.time")}</h2>
          <div className="filter-time" role="radiogroup" aria-label="Cook time">
            {[["any", "Any"], ["20", "20 min"], ["30", "30 min"], ["45", "45 min"]].map(([k, label]) => (
              <button key={k} type="button" role="radio" aria-checked={time === k} className={time === k ? "is-on" : ""} onClick={() => setFilter({ time: k })}>{label}</button>
            ))}
          </div>
          <MissingFilter />
        </div>
      </div>
      <footer className="filters-footer">
        <button type="button" className="text-link" disabled={!filterCount} onClick={reset}>{Copy.text("ui.clear.all")}</button>
        <button type="button" className="filters-show" onClick={() => go("/recipes")}>
          Show meals
          <span>{filterCount === 0 ? "All" : filterCount === 1 ? "1 filter" : `${filterCount} filters`}</span>
        </button>
      </footer>
    </section>
  );
}

export function Social() {
  const [prefs, setPrefs] = useState({
    other_recipes: true,
    comments: true,
    other_photos: true,
  });
  const [err, setErr] = useState("");

  useEffect(() => {
    api
      .household()
      .then((hh) => {
        const s = hh.prefs?.social || {};
        setPrefs((cur) => ({ ...cur, ...s }));
      })
      .catch((e) => setErr(e.message));
  }, []);

  async function toggle(key) {
    const next = { ...prefs, [key]: !prefs[key] };
    setPrefs(next);
    try {
      // Only this key: the server merges top-level prefs (#172).
      await api.putHousehold({ prefs: { social: next } });
    } catch (e) {
      setErr(e.message);
    }
  }

  function row(key, label) {
    const on = !!prefs[key];
    return (
      <button type="button" className={`pref-row${on ? " is-on" : ""}`} onClick={() => toggle(key)}>
        <span>
          <strong>{label}</strong>
        </span>
        <em>{on ? "On" : "Off"}</em>
      </button>
    );
  }

  return (
    <section className="screen">
      <header className="top sub">
        <button type="button" className="icon-btn" onClick={() => go("/settings")} aria-label="Back">
          ←
        </button>
        <h1>Social</h1>
        <span />
      </header>
      <div className="scroll pad">
        {err && <p className="banner err">{err}</p>}
        {row("other_recipes", "Recipes from other cooks")}
        {row("comments", "Comments & reviews")}
        {row("other_photos", "Photos from other cooks")}
      </div>
    </section>
  );
}

export function Newsletter() {
  const [on, setOn] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api
      .household()
      .then((hh) => setOn(Boolean(hh.prefs?.newsletter)))
      .catch((e) => setErr(e.message));
  }, []);

  async function toggle() {
    const next = !on;
    setOn(next);
    setErr("");
    try {
      // Only this key: the server merges top-level prefs (#172).
      await api.putHousehold({ prefs: { newsletter: next } });
    } catch (e) {
      setOn(!next);
      setErr(e.message);
    }
  }

  return (
    <section className="screen">
      <header className="top sub">
        <button type="button" className="icon-btn" onClick={() => go("/settings")} aria-label="Back">
          ←
        </button>
        <h1>Email newsletter</h1>
        <span />
      </header>
      <div className="scroll pad">
        {err && <p className="banner err" role="alert">{err}</p>}
        <label className="pref-row">
          <span>
            <strong>Email newsletter</strong>
          </span>
          <input type="checkbox" id="email-newsletter" checked={on} onChange={toggle} />
        </label>
        <p className="help">
          We'll send you our intermittent newsletter 'DinnerDesk Deals' with ways to save money, latest recipes and tips. You can unsubscribe in one click, at any time.
        </p>
        <button type="button" className="btn-secondary block" onClick={toggle}>
          {on ? "Unsubscribe" : "Subscribe"}
        </button>
      </div>
    </section>
  );
}

export function AccountSecurity() {
  const [status, setStatus] = useState(null);
  const [members, setMembers] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [toast, setToast] = useState("");
  const [householdName, setHouseholdName] = useState("");
  const [inviteLink, setInviteLink] = useState("");
  const [deleting, setDeleting] = useState(false);
  const join = useJoinReview();
  const [joinNote, setJoinNote] = useState("");
  const [joinToken, setJoinToken] = useState("");
  const [homePassword, setHomePassword] = useState("");
  const [deletingHome, setDeletingHome] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [changingPw, setChangingPw] = useState(false);
  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwSaved, setPwSaved] = useState(false);
  const [savedName, setSavedName] = useState("");
  const [menuFor, setMenuFor] = useState(null);
  const [joining, setJoining] = useState(false);
  const [editingEmail, setEditingEmail] = useState(false);
  const [newLogin, setNewLogin] = useState("");
  const [loginPassword, setLoginPassword] = useState("");

  useEffect(() => {
    api.auth
      .status()
      .then(setStatus)
      .catch((e) => setErr(e.message));
  }, []);

  useEffect(() => {
    if (status && status.authenticated) {
      api.household().then((household) => { setHouseholdName(household.name); setSavedName(household.name); }).catch((e) => setErr(e.message));
      api.householdMembers().then((r) => { setMembers(r.members); setJoinNote(r.note); }).catch((e) => setErr(e.message));
    }
  }, [status]);

  async function saveHouseholdName(e) {
    e.preventDefault();
    if (!householdName.trim()) return;
    setBusy(true);
    setErr("");
    try {
      const household = await api.putHousehold({ name: householdName.trim() });
      setHouseholdName(household.name);
      setSavedName(household.name);
      setToast(Copy.text("ui.household.name.saved"));
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  }

  async function emailResetLink() {
    setErr("");
    setBusy(true);
    try {
      await api.auth.forgotPassword({ email: status.email });
      setToast(`Reset link sent to ${status.has_email ? status.email : status.recovery_email}. It works once, for 1 hour.`);
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    } finally {
      setBusy(false);
    }
  }

  async function sendConfirmLink(email) {
    setErr("");
    setBusy(true);
    try {
      const r = await api.auth.verifyEmail(email ? { email, password: loginPassword } : {});
      setToast(`Confirm link sent to ${r.email}. It works once, for 24 hours.`);
      if (email) closeEmailPane();
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    } finally {
      setBusy(false);
    }
  }

  async function changeLogin(e) {
    e.preventDefault();
    const name = newLogin.trim();
    if (!name || !loginPassword) return;
    if (name.includes("@") || !status.has_email) return sendConfirmLink(name);
    if (!confirm("Remove your email and sign in with this username? Without an email, a forgotten password can't be reset.")) return;
    setErr("");
    setBusy(true);
    try {
      await api.auth.useUsername({ username: name, password: loginPassword });
      setStatus(await api.auth.status());
      closeEmailPane();
      setToast(Copy.text("ui.you.now.sign.in.with"));
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeRecoveryEmail() {
    if (!loginPassword) return setErr("Enter your password to remove the recovery email.");
    if (!confirm(Copy.text("ui.remove.your.recovery.email.without"))) return;
    setErr("");
    setBusy(true);
    try {
      await api.auth.removeRecoveryEmail({ password: loginPassword });
      setStatus(await api.auth.status());
      closeEmailPane();
      setToast(Copy.text("ui.recovery.email.removed"));
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    } finally {
      setBusy(false);
    }
  }

  function closeEmailPane() {
    setEditingEmail(false);
    setNewLogin("");
    setLoginPassword("");
  }

  async function makeInvite() {
    setErr("");
    try {
      const { token } = await api.createHouseholdInvite();
      setInviteLink(`${window.location.origin}/join/${token}`);
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    }
  }

  async function shareInvite() {
    try {
      if (navigator.share) {
        await navigator.share({ title: "Join my Dinner Desk household", url: inviteLink });
      } else { await copyInvite(); }
    } catch (e) { if (e.name !== "AbortError") setErr(e.message); }
  }

  async function copyInvite() {
    await navigator.clipboard.writeText(inviteLink);
    setToast("Invite link copied.");
  }

  async function householdAction(action) {
    setErr(""); setBusy(true);
    try { await action(); window.location.assign("/settings/account"); }
    catch (e) { setErr((e.body && e.body.message) || e.message); }
    finally { setBusy(false); }
  }

  async function removeMember(id) {
    if (!confirm("Remove this person from the household? They'll lose access immediately.")) return;
    try {
      await api.removeHouseholdMember(id);
      setMembers((cur) => cur.filter((m) => m.id !== id));
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    }
  }

  async function signOut() {
    await api.auth.logout();
    go("/login");
  }

  async function signOutEverywhere() {
    if (!confirm("Sign out of every device signed in to this account?")) return;
    await api.auth.logoutEverywhere();
    go("/login");
  }

  async function changePassword(e) {
    e.preventDefault();
    if (!currentPw || !newPw) return;
    setErr("");
    setBusy(true);
    try {
      await api.auth.changePassword({ current_password: currentPw, new_password: newPw });
      setCurrentPw("");
      setNewPw("");
      setChangingPw(false);
      setPwSaved(true);
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    } finally {
      setBusy(false);
    }
  }

  async function deleteAccount(e) {
    e.preventDefault();
    if (!deletePassword) return;
    setErr("");
    setBusy(true);
    try {
      await api.auth.deleteAccount({ password: deletePassword });
      go("/login");
    } catch (e) {
      setErr((e.body && e.body.message) || e.message);
    } finally {
      setBusy(false);
    }
  }

  if (!status) return null;
  const myRole = members.find((m) => m.email === status.email)?.household_role;
  const canManage = ["owner", "admin"].includes(myRole);
  const alone = members.filter((m) => m.email !== status.email).length === 0;
  const resetTo = status.has_email ? status.email : status.recovery_email;
  const roleName = { owner: "Owner", admin: "Admin", member: "Member" };
  const initial = (name) => (name || "?").trim().charAt(0).toUpperCase();
  const joined = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? "" : `Joined ${d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`;
  };

  return (
    <section className="screen">
      <header className="acct-top">
        <button type="button" className="acct-back" onClick={() => go("/more")} aria-label="Back">
          <Chevron dir="left" size={20} color="var(--ink)" />
        </button>
        <h1>Account &amp; security</h1>
        <span />
      </header>
      <div className="scroll">
        <div className="acct">
        {toast ? <p className="banner ok">{toast}</p> : null}
        {err ? <p className="banner err">{err}</p> : null}

        {!status.authenticated ? (
          <>
            <p className="help">You're not signed in to an account yet.</p>
            <button type="button" className="btn-primary block" onClick={() => go("/login")}>
              Sign in or create an account
            </button>
            <button type="button" className="list-link" onClick={() => go("/privacy")}>Privacy</button>
          </>
        ) : (
          <>
            <section className="acct-section">
              <h2>Account</h2>
              <div className="acct-card">
                <div className="acct-me">
                  <span className="acct-avatar is-big" aria-hidden="true">{initial(status.email)}</span>
                  <div className="acct-row-text">
                    <span className="acct-me-name">{status.email}</span>
                    <span className="acct-sub">{status.has_email ? `Signed in with email · ${status.email_verified ? "verified" : "not verified"}` : "Signed in with username"}</span>
                    {status.recovery_email && <span className="acct-sub">Recovery email: {status.recovery_email} · {status.email_verified ? "verified" : "not verified"}</span>}
                  </div>
                </div>
                {emailNudge(status) && (
                  <div className="acct-pane">
                    <p className="banner warn">
                      {emailNudge(status)} {resetTo ? Copy.text("ui.send.a.confirm.link.or") : Copy.text("ui.add.a.recovery.email.below")}
                    </p>
                  </div>
                )}
                {resetTo && !status.email_verified && (
                  <button type="button" className="acct-row has-sub" disabled={busy} onClick={() => sendConfirmLink()}>
                    <span className="acct-row-text">
                      <span className="acct-row-title">{Copy.text("ui.send.confirm.link")}</span>
                      <span className="acct-sub">To {resetTo}</span>
                    </span>
                    <Chevron />
                  </button>
                )}
                <button type="button" className="acct-row has-sub" aria-expanded={editingEmail} onClick={() => (editingEmail ? closeEmailPane() : setEditingEmail(true))}>
                  <span className="acct-row-text">
                    <span className="acct-row-title">
                      {status.has_email ? Copy.text("ui.change.or.remove.email") : status.recovery_email ? Copy.text("ui.change.or.remove.recovery.email") : Copy.text("ui.add.a.recovery.email")}
                    </span>
                    <span className="acct-sub">
                      {status.has_email ? Copy.text("ui.fix.a.typo.or.sign") : Copy.text("ui.reset.your.password.and.sign")}
                    </span>
                  </span>
                  <Chevron open={editingEmail} />
                </button>
                {editingEmail && (
                  <form className="acct-pane" onSubmit={changeLogin}>
                    <label className="block-label" htmlFor="new-login">
                      {status.has_email ? Copy.text("ui.new.email.or.a.username") : Copy.text("ui.recovery.email")}
                    </label>
                    <input className="field" id="new-login" type={status.has_email ? "text" : "email"} autoComplete="email" autoCapitalize="none" required
                      value={newLogin} onChange={(e) => setNewLogin(e.target.value)} />
                    <p className="help">{Copy.text("ui.well.email.a.confirm.link")}</p>
                    <label className="block-label" htmlFor="login-password">{Copy.text("ui.your.password")}</label>
                    <PasswordField id="login-password" autoComplete="current-password" required
                      value={loginPassword} onChange={(e) => setLoginPassword(e.target.value)} />
                    <button type="submit" className="btn-secondary block" disabled={busy || !newLogin.trim() || !loginPassword}>
                      {!status.has_email || newLogin.includes("@") || !newLogin.trim() ? "Send confirm link" : Copy.text("ui.use.username")}
                    </button>
                    {status.recovery_email && (
                      <button type="button" className="btn-secondary block danger" disabled={busy} onClick={removeRecoveryEmail}>
                        Remove recovery email
                      </button>
                    )}
                  </form>
                )}
                {resetTo && status.email_verified && (
                  <button type="button" className="acct-row has-sub" disabled={busy} onClick={emailResetLink}>
                    <span className="acct-row-text">
                      <span className="acct-row-title">{Copy.text("ui.reset.password")}</span>
                      <span className="acct-sub">{Copy.text("ui.well.email.you.a.reset")}</span>
                    </span>
                    <Chevron />
                  </button>
                )}
                <button type="button" className="acct-row has-sub" aria-expanded={changingPw} onClick={() => { setChangingPw(!changingPw); setPwSaved(false); }}>
                  <span className="acct-row-text">
                    <span className="acct-row-title">{Copy.text("ui.change.password")}</span>
                    <span className="acct-sub">{pwSaved ? Copy.text("ui.password.changed.other.devices.were") : Copy.text("ui.needs.your.current.password")}</span>
                  </span>
                </button>
                {changingPw && (
                  <form className="acct-pane" onSubmit={changePassword}>
                    <label className="block-label" htmlFor="current-password">{Copy.text("ui.current.password")}</label>
                    <PasswordField id="current-password" autoComplete="current-password" required
                      value={currentPw} onChange={(e) => setCurrentPw(e.target.value)} />
                    <label className="block-label" htmlFor="new-password">{Copy.text("ui.new.password")}</label>
                    <PasswordField id="new-password" autoComplete="new-password" required
                      value={newPw} onChange={(e) => setNewPw(e.target.value)} />
                    <button type="submit" className="btn-secondary block" disabled={busy || !currentPw || !newPw}>
                      {Copy.text("ui.change.password")}
                    </button>
                    <button type="button" className="btn-secondary block" onClick={() => { setChangingPw(false); setCurrentPw(""); setNewPw(""); }}>
                      Cancel
                    </button>
                  </form>
                )}
                <button type="button" className="acct-row" onClick={signOut}>
                  <span className="acct-row-title">{Copy.text("ui.sign.out")}</span>
                </button>
                <button type="button" className="acct-row has-sub" onClick={signOutEverywhere}>
                  <span className="acct-row-text">
                    <span className="acct-row-title">Sign out of all devices</span>
                    <span className="acct-sub">If a device was lost or you changed your password</span>
                  </span>
                </button>
              </div>
              <Tip id="settings.sign-out-everywhere">
                Signs out every device using this account — use this if a phone or laptop was lost
                or you just changed your password and want to be sure.
              </Tip>
            </section>

            <section className="acct-section">
              <h2>Household</h2>
              <div className="acct-card">
                <form className="acct-name" onSubmit={saveHouseholdName}>
                  <label htmlFor="household-name">{Copy.text("ui.household.name")}</label>
                  <div>
                    <input className="acct-input" id="household-name" value={householdName} maxLength={80} onChange={(e) => setHouseholdName(e.target.value)} required />
                    {householdName.trim() && householdName.trim() !== savedName && (
                      <button type="submit" className="acct-save" disabled={busy}>Save</button>
                    )}
                  </div>
                </form>
                <div className="acct-members-head">
                  <h3>Members</h3>
                  <span>{members.length}</span>
                </div>
                {joinNote && <p className="banner">{joinNote}</p>}
                {members.map((m) => {
                  const me = m.email === status.email;
                  const canRole = myRole === "owner";
                  const canRemove = canManage && m.household_role !== "owner";
                  const hasMenu = !me && (canRole || canRemove);
                  const open = menuFor === m.id;
                  return (
                    <div key={m.id} className={`acct-member${me ? " is-me" : ""}`}>
                      <div className="acct-member-row">
                        <span className="acct-avatar" aria-hidden="true">{initial(m.email)}</span>
                        <div className="acct-row-text">
                          <span className="acct-member-name">{me ? "You" : m.email}</span>
                          <span className="acct-sub">{me ? m.email : joined(m.joined_at)}</span>
                        </div>
                        <span className={`acct-badge is-${m.household_role}`}>{roleName[m.household_role] || m.household_role}</span>
                        {hasMenu ? (
                          <button type="button" className="acct-more" aria-label={`Manage ${m.email}`} aria-expanded={open} onClick={() => setMenuFor(open ? null : m.id)}>
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="var(--brand)" aria-hidden="true"><circle cx="5" cy="12" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="19" cy="12" r="2" /></svg>
                          </button>
                        ) : <span className="acct-more-spacer" />}
                      </div>
                      {open && (
                        <div className="acct-chips">
                          {canRole && <>
                            <button type="button" className="acct-chip" disabled={busy} onClick={() => householdAction(() => api.householdRole(m.id, m.household_role === "admin" ? "member" : "admin"))}>{m.household_role === "admin" ? "Remove admin" : "Make admin"}</button>
                            <button type="button" className="acct-chip" disabled={busy} onClick={() => { if (confirm("Make this member the household creator? You become an admin.")) householdAction(() => api.householdRole(m.id, "owner")); }}>{Copy.text("ui.make.owner")}</button>
                          </>}
                          {canRemove && <button type="button" className="acct-chip is-danger" onClick={() => removeMember(m.id)}>Remove…</button>}
                        </div>
                      )}
                    </div>
                  );
                })}
                <button type="button" className="acct-row" onClick={makeInvite}>
                  <span className="acct-invite-plus" aria-hidden="true">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2.6" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>
                  </span>
                  <span className="acct-invite-label">{Copy.text("ui.invite.someone")}</span>
                </button>
                {inviteLink && (
                  <div className="acct-pane">
                    <Tip id="settings.invite-link">
                      Someone new opens this link and creates an account in your household, with the same recipes, plan, and grocery list. Someone who already has an account pastes this same link into Join a household. Expires in 7 days, one-time use.
                    </Tip>
                    <p className="privacy-note">{Copy.text("privacy.invite.note")}</p>
                    <input className="field" aria-label="Household invite link" readOnly value={inviteLink} onFocus={(e) => e.target.select()} />
                    <button type="button" className="btn-secondary block" onClick={shareInvite}>
                      Copy link
                    </button>
                  </div>
                )}
              </div>

              <button type="button" className="acct-row has-sub is-alone" aria-expanded={joining} onClick={() => setJoining(!joining)}>
                <span className="acct-row-text">
                  <span className="acct-row-title">{Copy.text("ui.join.a.different.household")}</span>
                  <span className="acct-sub">Already have an account? Paste the invite link.</span>
                </span>
                <Chevron open={joining} />
              </button>
              {joining && (
                <div className="acct-card">
                  <div className="acct-pane">
                    <label className="block-label" htmlFor="join-household">Invite link</label>
                    <input id="join-household" className="field" placeholder="Paste the whole link" value={joinToken} disabled={busy} onChange={(e) => { join.reset(); setJoinToken(e.target.value); }} />
                    <p className="help">{Copy.text("ui.the.whole.link.works.the")}</p>
                    {join.panel}
                    <button className="btn-secondary block" disabled={busy || !joinToken.trim()} onClick={async () => {
                      const token = joinToken.trim().split("/").pop();
                      if (join.choices) {
                        await householdAction(() => api.joinHousehold(token, join.choices));
                        join.reset();
                        return;
                      }
                      setBusy(true); setErr("");
                      try { await join.preview(token); }
                      catch (e) { setErr(e.body?.message || e.message); }
                      finally { setBusy(false); }
                    }}>{join.choices ? Copy.text("ui.join.household") : Copy.text("join.review")}</button>
                  </div>
                </div>
              )}
            </section>

            <section className="acct-section">
              <h2>Privacy</h2>
              <div className="acct-card">
                <button type="button" className="acct-row" onClick={() => go("/privacy")}>
                  <span className="acct-row-title">Privacy</span>
                  <Chevron />
                </button>
              </div>
            </section>

            <section className="acct-section is-danger">
              <h2>Leave or delete</h2>
              <div className="acct-card">
                <button type="button" className="acct-row is-danger" disabled={busy} onClick={() => { if (confirm("Leave this household and start an empty solo household?")) householdAction(() => api.leaveHousehold()); }}>
                  <span className="acct-row-title">{Copy.text("ui.leave.household")}</span>
                  <span className="acct-sub">You'll start fresh in your own household. Shared plans stay here.</span>
                </button>
                {canManage && (
                  <button type="button" className="acct-row is-danger" aria-expanded={deletingHome} onClick={() => setDeletingHome(!deletingHome)}>
                    <span className="acct-row-title">{Copy.text("ui.delete.household")}</span>
                    <span className="acct-sub">Removes plans and kitchen data for every member.</span>
                  </button>
                )}
                {canManage && deletingHome && (
                  <div className="acct-pane">
                    <p className="help">Permanently removes this shared kitchen and its plans. Everyone keeps their account and receives an empty solo household. Anonymous meal votes are retained.</p>
                    <PasswordField autoComplete="current-password" aria-label="Password to delete household" value={homePassword} onChange={(e) => setHomePassword(e.target.value)} />
                    <button className="btn-secondary block danger" disabled={busy || !homePassword} onClick={() => householdAction(() => api.deleteHousehold(homePassword))}>{Copy.text("ui.confirm.household.deletion")}</button>
                  </div>
                )}
                <button type="button" className="acct-row is-danger" aria-expanded={deleting} onClick={() => setDeleting(!deleting)}>
                  <span className="acct-row-title">{Copy.text("ui.delete.account")}</span>
                  <span className="acct-sub">{alone ? "Deletes this household too." : "The household stays for its other members."}</span>
                </button>
                {deleting && (
                  <form className="acct-pane" onSubmit={deleteAccount}>
                    <p className="help">{Copy.text("ui.anonymous.meal.votes.are.retained")}</p>
                    <p className="help">
                      {alone
                        ? Copy.text("ui.this.deletes.your.account.and")
                        : Copy.text("ui.this.deletes.your.account.and.2")}
                    </p>
                    <label className="block-label" htmlFor="delete-password">{Copy.text("ui.your.password")}</label>
                    <PasswordField id="delete-password" autoComplete="current-password"
                      value={deletePassword} onChange={(e) => setDeletePassword(e.target.value)} required />
                    <button type="submit" className="btn-secondary block danger" disabled={busy || !deletePassword}>
                      Delete my account
                    </button>
                    <button type="button" className="btn-secondary block" onClick={() => { setDeleting(false); setDeletePassword(""); }}>
                      Cancel
                    </button>
                  </form>
                )}
              </div>
              <p className="acct-note">Each of these asks you to confirm first.</p>
            </section>
          </>
        )}
        </div>
      </div>
    </section>
  );
}

function Chevron({ dir = "right", open = false, size = 16, color = "var(--muted)" }) {
  return (
    <svg className={`acct-chev${open ? " is-open" : ""}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={dir === "left" ? "M15 5l-7 7 7 7" : "M9 5l7 7-7 7"} />
    </svg>
  );
}
