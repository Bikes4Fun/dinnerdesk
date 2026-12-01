import { useEffect, useState } from "react";
import { api, photoSrc } from "../api.js";
import { go } from "../nav.js";
import { parseIngLine } from "../parseIngredient.js";
import { RecipeEditorFields, serializeSteps, stepsFromRecipe } from "../RecipeEditor.jsx";

export function RecipeDrafts() {
  const [rows, setRows] = useState(null);
  const [filter, setFilter] = useState("");
  const [draft, setDraft] = useState(null);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  async function refresh() {
    try { setRows((await api.recipeDrafts()).drafts); }
    catch (e) { setError(e.message); }
  }
  useEffect(() => { refresh(); }, []);

  async function open(row) {
    if (row.recipe_id) {
      go(`/recipes/${row.recipe_id}`);
      return;
    }
    setOpening(true);
    setError("");
    try { setDraft(await api.recipeDraft(row.key)); }
    catch (e) { setError(e.message); }
    finally { setOpening(false); }
  }

  if (draft) return <DraftEditor initial={draft} onBack={() => { setDraft(null); refresh(); }} />;
  const visible = rows?.filter(row => [row.name, ...row.reasons].join(" ").toLowerCase().includes(filter.trim().toLowerCase()));
  return <>
    <div className="recipe-inline-actions">
      <label>Search drafts <input className="field" type="search" value={filter} onChange={e => setFilter(e.target.value)} /></label>
      <button type="button" className="btn-secondary" disabled={opening}
        onClick={() => setDraft({ key: "new", revision: 0 })}>New draft</button>
    </div>
    {error && <p role="alert" className="banner err">{error}</p>}
    {!rows && !error && <p>Loading drafts…</p>}
    {visible?.length === 0 && <p>No matching drafts.</p>}
    {visible?.map(row => (
      <article key={row.key} className="review-card">
        <h2><button type="button" className="text-link" disabled={opening} onClick={() => open(row)}>{row.name}</button></h2>
        <p className="muted">{row.reasons.join(" · ")}</p>
      </article>
    ))}
  </>;
}

function DraftEditor({ initial, onBack }) {
  const [record, setRecord] = useState(initial);
  const [name, setName] = useState(initial.name ?? "");
  const [servings, setServings] = useState(initial.servings ?? 4);
  const [minutes, setMinutes] = useState(initial.cooking_minutes ?? "");
  const [ings, setIngs] = useState((initial.ingredients ?? []).map(ing =>
    typeof ing === "string" ? ing : [ing?.quantity, ing?.name].filter(Boolean).join(" ")
  ).join("\n"));
  const [steps, setSteps] = useState(() => stepsFromRecipe(initial.instructions));
  const [tags, setTags] = useState((initial.tags ?? []).join(", "));
  const [rewritten, setRewritten] = useState(initial.instructions_copied_from_third_party === false || initial.key === "new");
  const [photo, setPhoto] = useState(null);
  const [savedPhoto, setSavedPhoto] = useState(initial.photo_data || (initial.photo_path && photoSrc(initial.photo_path)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const preview = photo ?? savedPhoto;

  async function choosePhoto(event) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    setError("");
    if (file.size > 5_000_000) {
      setError("Choose a photo under 5 MB.");
      input.value = "";
      return;
    }
    setBusy(true);
    try {
      setPhoto(await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error("Couldn't read this photo."));
        reader.readAsDataURL(file);
      }));
      setSaved(false);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); input.value = ""; }
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      setRecord(await api.saveRecipeDraft(record.key, {
        revision: record.revision, name, servings: Number(servings) || 4,
        cooking_minutes: minutes === "" ? null : Number(minutes),
        ingredients: ings.split("\n").map(parseIngLine).filter(Boolean),
        instructions: serializeSteps(steps), tags: tags.split(",").map(tag => tag.trim()).filter(Boolean),
        instructions_copied_from_third_party: !rewritten, photo_data: photo,
      }));
      if (photo !== null) {
        setSavedPhoto(photo);
        setPhoto(null);
      }
      setSaved(true);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  return (
    <form onSubmit={save} onChange={() => setSaved(false)}>
      <div className="recipe-inline-actions">
        <button type="button" className="btn-secondary" onClick={onBack} disabled={busy}>Back to drafts</button>
        <button type="submit" className="btn-primary" disabled={busy}>Save draft</button>
        {saved && <span role="status">Draft saved</span>}
      </div>
      {error && <p role="alert" className="banner err">{error}</p>}
      <p className="help">Draft changes are private to admins.</p>
      <fieldset className="recipe-edit-fields" disabled={busy}>
        <RecipeEditorFields {...{ name, setName, servings, setServings, minutes, setMinutes, ings, setIngs, steps, setSteps }} />
        <label className="block-label">Tags <input className="field" value={tags} onChange={e => setTags(e.target.value)} /></label>
        <label><input type="checkbox" checked={rewritten} onChange={e => setRewritten(e.target.checked)} /> Steps are in my own words</label>
        <label className="block-label">Draft photo <input type="file" accept="image/jpeg,image/png,image/webp" onChange={choosePhoto} /></label>
        {preview && <>
          <img src={preview} alt="Draft recipe" style={{ display: "block", maxWidth: "min(100%, 320px)" }} />
          <button type="button" className="text-link" onClick={() => { setPhoto(""); setSaved(false); }}>Remove photo</button>
        </>}
      </fieldset>
    </form>
  );
}
