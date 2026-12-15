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
const CUSTOM_QTY = "__custom__";
const DEFAULT_QTY_TYPES = [
  { value: "count", label: "# of items" },
  { value: "oz", label: "Ounce (oz)" },
  { value: "lb", label: "Pound (lb)" },
  { value: "can", label: "Can" },
];

export function IngredientCatalog() {
  const [items, setItems] = useState(null);
  const [quantityTypes, setQuantityTypes] = useState(DEFAULT_QTY_TYPES);
  const [query, setQuery] = useState("");
  const [duplicatesOnly, setDuplicatesOnly] = useState(false);
  const [edit, setEdit] = useState(null);
  const [source, setSource] = useState(null);
  const [additionalSources, setAdditionalSources] = useState([]);
  const [findTarget, setFindTarget] = useState("");
  const [target, setTarget] = useState(null);
  const [expandedRecipes, setExpandedRecipes] = useState({});
  const [customQtyKey, setCustomQtyKey] = useState(null);
  const [customQtyValue, setCustomQtyValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function refresh() {
    const data = await api.adminIngredients();
    setItems(data.items);
    if (Array.isArray(data.quantity_types) && data.quantity_types.length) {
      setQuantityTypes(data.quantity_types);
    }
  }
  useEffect(() => { refresh().catch(e => setError(e.message)); }, []);

  const qtyLabel = value => quantityTypes.find(t => t.value === value)?.label || value || quantityTypes[0]?.label || "# of items";
  const isPresetQty = value => quantityTypes.some(t => t.value === value);
  const effectiveQty = item => item.quantity_type || item.suggested_quantity_type || "count";
  const qtyOptions = current => (!current || current === CUSTOM_QTY || isPresetQty(current))
    ? quantityTypes
    : [...quantityTypes, { value: current, label: current }];

  async function run(action, message, { keepOpen = false } = {}) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      if (!keepOpen) {
        setEdit(null);
        setSource(null);
      }
      setCustomQtyKey(null);
      setNotice(message);
      await refresh();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function startEdit(item) {
    setError("");
    setSource(null);
    setCustomQtyKey(null);
    setEdit({
      ...item,
      quantity_type: effectiveQty(item),
      custom_quantity_type: "",
    });
  }

  function saveQuantityType(item, nextType) {
    run(
      () => api.saveAdminIngredient({ name: item.name, zone: item.zone, quantity_type: nextType }, item.key),
      nextType ? `Updated quantity type for ${item.name}.` : `Reset quantity type for ${item.name} to suggested.`,
      { keepOpen: true },
    );
  }

  function combine(item) {
    setEdit(null);
    setSource(item);
    setAdditionalSources([]);
    setFindTarget("");
    setTarget(null);
    setError("");
  }

  function toggleCombineSource(item) {
    const picked = additionalSources.some(selected => selected.key === item.key);
    const next = picked ? additionalSources.filter(selected => selected.key !== item.key) : [...additionalSources, item];
    setAdditionalSources(next);
    // The first ingredient picked is the keeper until you choose another, as with a single pick.
    if (!picked && !target) setTarget(item);
    if (picked && target?.key === item.key) setTarget(next[0] || null);
  }

  function toggleRecipes(key) {
    setExpandedRecipes(prev => ({ ...prev, [key]: !prev[key] }));
  }

  const visible = (items || []).filter(i => (!duplicatesOnly || i.duplicate_group) &&
    i.name.toLowerCase().includes(query.trim().toLowerCase()));
  const candidates = source ? (items || []).filter(i => i.key !== source.key &&
    i.name.toLowerCase().includes(findTarget.trim().toLowerCase()))
    .sort((a, b) => Number(b.duplicate_group === source.duplicate_group && !!source.duplicate_group) -
      Number(a.duplicate_group === source.duplicate_group && !!source.duplicate_group)).slice(0, 12) : [];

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
            const quantityType = edit.quantity_type === CUSTOM_QTY
              ? edit.custom_quantity_type.trim()
              : edit.quantity_type;
            run(
              () => api.saveAdminIngredient({ name: edit.name, zone: edit.zone, quantity_type: quantityType }, edit.key),
              "Ingredient saved.",
            );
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
              <label className="block-label">Quantity type{" "}
                <select
                  value={edit.quantity_type}
                  onChange={e => {
                    const next = e.target.value;
                    setEdit({
                      ...edit,
                      quantity_type: next,
                      custom_quantity_type: next === CUSTOM_QTY ? edit.custom_quantity_type : "",
                    });
                  }}
                >
                  {qtyOptions(edit.quantity_type).map(opt => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                  <option value={CUSTOM_QTY}>Other (custom)…</option>
                </select>
              </label>
              {edit.quantity_type === CUSTOM_QTY && (
                <label className="block-label">Custom quantity type
                  <input
                    className="field"
                    maxLength={40}
                    required
                    placeholder="e.g. stick, loaf, sprig"
                    value={edit.custom_quantity_type}
                    onChange={e => setEdit({ ...edit, custom_quantity_type: e.target.value })}
                  />
                </label>
              )}
              {edit.suggested_quantity_type && (
                <p className="muted catalog-qty-suggestion">
                  {edit.recipes?.length ? "Suggested from recipes: " : "Suggested: "}
                  <strong>{qtyLabel(edit.suggested_quantity_type)}</strong>
                  {edit.quantity_type !== edit.suggested_quantity_type && (
                    <>
                      {" · "}
                      <button
                        type="button"
                        className="text-link"
                        onClick={() => setEdit({
                          ...edit,
                          quantity_type: edit.suggested_quantity_type,
                          custom_quantity_type: "",
                        })}
                      >
                        Reset to suggested
                      </button>
                    </>
                  )}
                </p>
              )}
              {edit.recipes?.length > 0 && (
                <div className="catalog-recipes catalog-recipes-in-form">
                  <p className="catalog-recipes-heading">
                    Used in {edit.recipes.length} {edit.recipes.length === 1 ? "recipe" : "recipes"}
                  </p>
                  <ul className="catalog-recipe-list">
                    {edit.recipes.slice(0, 5).map(recipe => (
                      <li key={recipe.id}>
                        <span>{recipe.name}</span>
                        {recipe.quantity ? <span className="muted"> · {recipe.quantity}</span> : null}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="recipe-inline-actions">
                <button type="submit" className="btn-primary">Save ingredient</button>
                <button type="button" className="btn-secondary" onClick={() => setEdit(null)}>Cancel</button>
              </div>
            </fieldset>
          </form>
        ) : source ? (
          <div className="review-card">
            <h2>Combine {source.name}</h2>
            <p>Select every ingredient to combine with {source.name}, then choose the one to keep.</p>
            <label className="block-label">Find ingredients
              <input className="field" type="search" value={findTarget} disabled={busy}
                onChange={e => setFindTarget(e.target.value)} />
            </label>
            {candidates.length === 0 && <p>No matching ingredients.</p>}
            <div className="recipe-inline-actions">
              {candidates.map(item => {
                const selected = additionalSources.some(entry => entry.key === item.key);
                return (
                  <button type="button" className={selected ? "btn-primary" : "btn-secondary"}
                    aria-pressed={selected} key={item.key} disabled={busy} onClick={() => toggleCombineSource(item)}>
                    {item.name}
                  </button>
                );
              })}
            </div>
            {additionalSources.length > 0 && (
              <>
                <p>Keep which one? The others are combined into it and removed.</p>
                <div className="recipe-inline-actions">
                  {[source, ...additionalSources].map(item => (
                    <button type="button" className={target?.key === item.key ? "btn-primary" : "btn-secondary"}
                      aria-label={`Keep ${item.name}`} aria-pressed={target?.key === item.key} key={item.key}
                      disabled={busy} onClick={() => setTarget(item)}>
                      {target?.key === item.key ? `Keep: ${item.name}` : `Remove: ${item.name}`}
                    </button>
                  ))}
                </div>
              </>
            )}
            <div className="recipe-inline-actions">
              <button type="button" className="btn-primary" disabled={busy || !target || additionalSources.length === 0}
                onClick={() => {
                  const removed = [source, ...additionalSources].filter(item => item.key !== target.key);
                  run(
                    () => api.combineAdminIngredients(removed[0].key, target.key, removed.slice(1).map(item => item.key)),
                    `Combined into ${target.name}.`,
                  );
                }}>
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
              <label>
                <input type="checkbox" checked={duplicatesOnly} onChange={e => setDuplicatesOnly(e.target.checked)} />
                Possible duplicates
              </label>
              <button type="button" className="btn-primary" disabled={busy || !items}
                onClick={() => {
                  setError("");
                  setCustomQtyKey(null);
                  setEdit({ name: "", zone: "dry", quantity_type: "count", custom_quantity_type: "" });
                }}>Add ingredient</button>
            </div>
            {items && <p className="muted">{visible.length} of {items.length} ingredients</p>}
            {!items && !error && <p>Loading ingredients…</p>}
            {items && !visible.length && <p>No matching ingredients.</p>}
            {visible.map(item => {
              const currentQty = effectiveQty(item);
              const isSuggested = !item.quantity_type;
              const recipes = item.recipes || [];
              const expanded = Boolean(expandedRecipes[item.key]);
              const visibleRecipes = expanded ? recipes : recipes.slice(0, 5);
              return (
                <article className="review-card catalog-card" key={item.key}>
                  <h2>{item.name}</h2>
                  <p className="muted catalog-zone">{ZONES[item.zone]}</p>
                  {item.duplicate_group && <p className="muted">Possible duplicate · {item.duplicate_group}</p>}

                  <div className="catalog-qty-row">
                    <label className="catalog-qty-label">
                      <span>Quantity type</span>{" "}
                      <select
                        className="catalog-qty-select"
                        disabled={busy}
                        value={customQtyKey === item.key ? CUSTOM_QTY : currentQty}
                        onChange={e => {
                          const next = e.target.value;
                          if (next === CUSTOM_QTY) {
                            setCustomQtyKey(item.key);
                            setCustomQtyValue(item.quantity_type && !isPresetQty(item.quantity_type) ? item.quantity_type : "");
                          } else {
                            saveQuantityType(item, next);
                          }
                        }}
                      >
                        {qtyOptions(currentQty).map(opt => (
                          <option key={opt.value} value={opt.value}>{opt.label}</option>
                        ))}
                        <option value={CUSTOM_QTY}>Other (custom)…</option>
                      </select>
                    </label>
                    {isSuggested ? (
                      <span className="catalog-qty-badge is-suggested">Suggested</span>
                    ) : item.suggested_quantity_type && item.quantity_type !== item.suggested_quantity_type ? (
                      <button
                        type="button"
                        className="text-link catalog-qty-reset"
                        disabled={busy}
                        onClick={() => saveQuantityType(item, "")}
                      >
                        Use suggested ({qtyLabel(item.suggested_quantity_type)})
                      </button>
                    ) : null}
                  </div>

                  {customQtyKey === item.key && (
                    <form
                      className="catalog-custom-qty"
                      onSubmit={event => {
                        event.preventDefault();
                        const val = customQtyValue.trim();
                        if (val) saveQuantityType(item, val);
                      }}
                    >
                      <input
                        className="field"
                        maxLength={40}
                        required
                        disabled={busy}
                        placeholder="e.g. stick, loaf, sprig"
                        aria-label={`Custom quantity type for ${item.name}`}
                        value={customQtyValue}
                        onChange={e => setCustomQtyValue(e.target.value)}
                      />
                      <button type="submit" className="btn-primary" disabled={busy || !customQtyValue.trim()}>Save</button>
                      <button type="button" className="btn-secondary" disabled={busy}
                        onClick={() => setCustomQtyKey(null)}>Cancel</button>
                    </form>
                  )}

                  {recipes.length === 0 ? (
                    <p className="muted catalog-recipes-empty">Used in 0 public recipes</p>
                  ) : (
                    <div className="catalog-recipes">
                      <p className="catalog-recipes-heading">
                        Used in {recipes.length} {recipes.length === 1 ? "recipe" : "recipes"}
                      </p>
                      <ul className="catalog-recipe-list">
                        {visibleRecipes.map(recipe => (
                          <li key={recipe.id}>
                            <a
                              href={`/recipes/${recipe.id}`}
                              onClick={event => { event.preventDefault(); go(`/recipes/${recipe.id}`); }}
                            >
                              {recipe.name}
                            </a>
                            {recipe.quantity ? <span className="muted"> · {recipe.quantity}</span> : null}
                          </li>
                        ))}
                      </ul>
                      {recipes.length > 5 && (
                        <button
                          type="button"
                          className="text-link catalog-recipes-toggle"
                          onClick={() => toggleRecipes(item.key)}
                        >
                          {expanded ? "Show fewer" : `Show all ${recipes.length} recipes`}
                        </button>
                      )}
                    </div>
                  )}

                  <div className="recipe-inline-actions">
                    <button type="button" className="btn-secondary" disabled={busy}
                      onClick={() => startEdit(item)}>Edit</button>
                    <button type="button" className="btn-secondary" disabled={busy} onClick={() => combine(item)}>Combine</button>
                    <button type="button" className="btn-secondary" disabled={busy} onClick={() => {
                      if (window.confirm(`Remove ${item.name} from the shared ingredient catalog?`)) {
                        run(() => api.removeAdminIngredient(item.key), "Ingredient removed.");
                      }
                    }}>Remove</button>
                  </div>
                </article>
              );
            })}
          </>
        )}
      </div>
    </section>
  );
}
