import { useState } from "react";
import { api } from "./api.js";
import { TestedSeal } from "./ReviewedBadge.jsx";
import { useWeek } from "./week.jsx";

export function RecipeThumbnailActions({ recipe, onChange, inline = false }) {
  const [busy, setBusy] = useState(false);
  const { toast } = useWeek();
  const followUp = Boolean(recipe.to_edit || recipe.delete_requested);
  async function toggle(e, reviewed) {
    e.preventDefault(); e.stopPropagation(); setBusy(true);
    try {
      if (reviewed) {
        const next = await api.reviewRecipe(recipe.id, !recipe.reviewed);
        onChange({ id: recipe.id, reviewed: next.reviewed });
      } else {
        const next = await api.recipeWorkflow(recipe.id, { to_edit: !followUp, delete_requested: false });
        onChange({ id: recipe.id, to_edit: next.to_edit, delete_requested: next.delete_requested });
      }
    } catch (e) { toast(e.message); }
    finally { setBusy(false); }
  }
  return (
    <div className={`card-admin-actions${inline ? " is-inline" : ""}`}>
    <button type="button" className="card-review" aria-pressed={Boolean(recipe.reviewed)} disabled={busy}
      aria-label={`${recipe.reviewed ? "Remove Kitchen-tested from" : "Mark Kitchen-tested:"} ${recipe.name}`}
      onClick={(e) => toggle(e, true)}><TestedSeal />{recipe.reviewed ? "Kitchen-tested" : "Mark tested"}</button>
    <button type="button" className="card-review" aria-pressed={followUp} disabled={busy}
      aria-label={`${followUp ? "Clear follow-up:" : "Flag for follow-up:"} ${recipe.name}`}
      onClick={(e) => toggle(e, false)}>{followUp ? "✓ Follow-up" : "Follow-up"}</button>
    </div>
  );
}
