import { useEffect, useState } from "react";
import { api } from "../api.js";
import { go } from "../nav.js";
import { IngredientAdminTabs } from "../IngredientAdminTabs.jsx";

const ZONES = {
  produce: "Produce",
  fridge: "Fridge",
  freezer: "Freezer",
  dry: "Dry goods",
  spices: "Spices",
};

export function IngredientCatalog() {
  const [items, setItems] = useState(null);
  const [query, setQuery] = useState("");
  const [edit, setEdit] = useState(null);
  const [source, setSource] = useState(null);
  const [findTarget, setFindTarget] = useState("");
  const [target, setTarget] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function refresh() {
    const data = await api.adminIngredients();
    setItems(data.items);
  }
  useEffect(() => { refresh().catch(e => setError(e.message)); }, []);

  async function run(action, message) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      setEdit(null);
      setSource(null);
      setNotice(message);
      await refresh();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function combine(item) {
    setEdit(null);
    setSource(item);
    setFindTarget("");
    setTarget(null);
    setError("");
  }

  const visible = (items || []).filter(i => i.name.toLowerCase().includes(query.trim().toLowerCase()));
  const candidates = source ? (items || []).filter(i => i.key !== source.key &&
    i.name.toLowerCase().includes(findTarget.trim().toLowerCase())).slice(0, 12) : [];

  return (
    <section className="screen">
      <header className="top sub">
        <button type="button" className="icon-btn" onClick={() => go("/settings/admin")} aria-label="Back">←</button>
        <h1>Ingredients</h1><span />
      </header>
      <IngredientAdminTabs current="catalog" />
      <div className="scroll pad ingredient-review">
        {error && <p className="banner err" role="alert">{error}</p>}
        {notice && <p className="banner ok" role="status">{notice}</p>}
        {edit ? (
          <form className="review-card" onSubmit={event => {
            event.preventDefault();
            run(() => api.saveAdminIngredient({ name: edit.name, zone: edit.zone }, edit.key), "Ingredient saved.");
          }}>
            <h2>{edit.key ? "Edit ingredient" : "Add ingredient"}</h2>
            <fieldset disabled={busy}>
              <label className="block-label">Name
                <input className="field" maxLength={150} required value={edit.name}
                  onChange={e => setEdit({ ...edit, name: e.target.value })} />
              </label>
              <label className="block-label">Pantry section{" "}
                <select value={edit.zone} onChange={e => setEdit({ ...edit, zone: e.target.value })}>
                  {Object.entries(ZONES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
              </label>
              <div className="recipe-inline-actions">
                <button type="submit" className="btn-primary">Save ingredient</button>
                <button type="button" className="btn-secondary" onClick={() => setEdit(null)}>Cancel</button>
              </div>
            </fieldset>
          </form>
        ) : source ? (
          <div className="review-card">
            <h2>Combine {source.name}</h2>
            <p>Choose the ingredient to keep. Searches for {source.name} will find that entry.</p>
            <label className="block-label">Find ingredient to keep
              <input className="field" type="search" value={findTarget} disabled={busy}
                onChange={e => { setFindTarget(e.target.value); setTarget(null); }} />
            </label>
            {candidates.length === 0 && <p>No matching ingredients.</p>}
            <div className="recipe-inline-actions">
              {candidates.map(item => (
                <button type="button" className={target?.key === item.key ? "btn-primary" : "btn-secondary"}
                  aria-pressed={target?.key === item.key} key={item.key} disabled={busy} onClick={() => setTarget(item)}>
                  {item.name}
                </button>
              ))}
            </div>
            <div className="recipe-inline-actions">
              <button type="button" className="btn-primary" disabled={busy || !target}
                onClick={() => run(() => api.combineAdminIngredients(source.key, target.key), `Combined into ${target.name}.`)}>
                {target ? `Keep ${target.name} and combine` : "Combine ingredients"}
              </button>
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => setSource(null)}>Cancel</button>
            </div>
          </div>
        ) : (
          <>
            <div className="recipe-inline-actions">
              <label>Search ingredients{" "}
                <input className="field" type="search" value={query} onChange={e => setQuery(e.target.value)} />
              </label>
              <button type="button" className="btn-primary" disabled={busy || !items}
                onClick={() => { setError(""); setEdit({ name: "", zone: "dry" }); }}>Add ingredient</button>
            </div>
            {items && <p className="muted">{visible.length} of {items.length} ingredients</p>}
            {!items && !error && <p>Loading ingredients…</p>}
            {items && !visible.length && <p>No matching ingredients.</p>}
            {visible.map(item => (
              <article className="review-card" key={item.key}>
                <h2>{item.name}</h2>
                <p className="muted">{ZONES[item.zone]}</p>
                <div className="recipe-inline-actions">
                  <button type="button" className="btn-secondary" disabled={busy}
                    onClick={() => { setError(""); setEdit(item); }}>Edit</button>
                  <button type="button" className="btn-secondary" disabled={busy} onClick={() => combine(item)}>Combine</button>
                  <button type="button" className="btn-secondary" disabled={busy} onClick={() => {
                    if (window.confirm(`Remove ${item.name} from the shared ingredient catalog?`)) {
                      run(() => api.removeAdminIngredient(item.key), "Ingredient removed.");
                    }
                  }}>Remove</button>
                </div>
              </article>
            ))}
          </>
        )}
      </div>
    </section>
  );
}
