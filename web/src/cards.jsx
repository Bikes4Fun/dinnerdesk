import { RecipeTile, RecipeTileAddButton, RecipeTileHeartButton } from "./RecipeTile.jsx";
import { RecipeThumbnailActions } from "./RecipeThumbnailActions.jsx";
import { api } from "./api.js";
import { useWeek } from "./week.jsx";

export function hasTag(r, tag) {
  return (r.tags || []).includes(tag);
}

function useRecipeTileProps(recipe, onChange, admin, inline) {
  const { weekIds, toggleRecipe } = useWeek();
  const on = weekIds.has(recipe.id);
  async function heart() {
    const next = await api.favorite(recipe.id, !recipe.favorited);
    onChange?.({ ...recipe, favorited: next.favorited });
  }
  const adminActions = admin ? <RecipeThumbnailActions recipe={recipe} onChange={onChange} inline={inline} /> : null;
  const overlays = recipe.coming_soon ? null : (
    <>
      <RecipeTileHeartButton on={Boolean(recipe.favorited)} onClick={heart} />
      <RecipeTileAddButton onPlan={on} onClick={() => { if (!on) toggleRecipe(recipe); }} />
    </>
  );
  return {
    adminActions,
    tile: {
      name: recipe.name,
      photoPath: recipe.photo_path,
      recipeId: recipe.id,
      minutes: recipe.cooking_minutes,
      reviewed: Boolean(recipe.reviewed),
      comingSoon: Boolean(recipe.coming_soon),
      overlays,
    },
  };
}

export function RecipeCard({ recipe, onChange, admin = false }) {
  const { tile, adminActions } = useRecipeTileProps(recipe, onChange, admin, false);
  return (
    <div className="card">
      <RecipeTile {...tile} overlays={<>{tile.overlays}{adminActions}</>} />
    </div>
  );
}

export function RecipeRow({ recipe, onChange, admin = false }) {
  const { tile, adminActions } = useRecipeTileProps(recipe, onChange, admin, true);
  return (
    <div className="recipe-row">
      <RecipeTile {...tile} metaPlacement="beside" />
      {adminActions}
    </div>
  );
}
