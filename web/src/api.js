import { recordError, trail } from "./trail.js";
import { Copy } from "./Copy.js";

// Copies of recent answers, so screens still show something on a weak or no connection (like
// the iPhone's ResponseCache). Only a fallback: the network is always tried first. Kept per
// browser and cleared whenever the account or household changes.
const CACHE = "dd.cache:";
const ACCOUNT_CHANGES = /^\/api\/(auth\/|guest\/|household\/(join|leave|delete|accept-invite))/;

function cacheGet(key) {
  try {
    const v = localStorage.getItem(CACHE + key);
    return v == null ? undefined : JSON.parse(v);
  } catch {
    return undefined;
  }
}

function cachePut(key, data) {
  try {
    localStorage.setItem(CACHE + key, JSON.stringify(data));
  } catch { /* storage full or blocked */ }
}

function clearCache() {
  try {
    Object.keys(localStorage).filter((k) => k.startsWith(CACHE)).forEach((k) => localStorage.removeItem(k));
  } catch { /* storage blocked */ }
}

async function req(path, options = {}) {
  // Screens handle recoverable request errors; unhandled failures reach App's boundary.
  const { cacheAs, ...rest } = options;
  const method = (rest.method || "GET").toUpperCase();
  const key = cacheAs || (method === "GET" ? path : null);
  if (!key) {
    const data = await request(path, rest);
    if (ACCOUNT_CHANGES.test(path)) clearCache();
    return data;
  }
  try {
    const data = await request(path, rest);
    cachePut(key, data);
    return data;
  } catch (e) {
    // No connection: fetch fails without an HTTP status. Server errors still show as errors.
    if (e.status === undefined && e.name !== "AbortError") {
      const saved = cacheGet(key);
      if (saved !== undefined) return saved;
    }
    throw e;
  }
}

const BASE = "";

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      // Shows in the server log next to any request it couldn't take (#2).
      "X-Dinnerdesk-App": import.meta.env?.VITE_BUILD ? `web ${import.meta.env.VITE_BUILD}` : "web",
      ...(options.headers || {}),
    },
  });
  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      if (res.ok) {
        const err = new Error(res.statusText || "Request failed");
        err.status = res.status;
        throw err;
      }
      data = { error: "bad_response", detail: text.slice(0, 120) };
    }
  }
  if (!res.ok) {
    const detail = data && data.detail;
    const usable = typeof detail === "string" && !detail.trim().startsWith("<");
    const messages = {
      401: Copy.text("ui.please.sign.in.again.to"),
      403: Copy.text("ui.you.dont.have.access.to"),
      404: Copy.text("ui.this.action.is.currently.unavailable"),
      405: Copy.text("ui.this.action.is.currently.unavailable"),
    };
    // A server error that explains itself (e.g. email is down) is shown as written.
    const explained = res.status >= 500 && data && typeof data.message === "string" ? data.message : "";
    const message = explained || messages[res.status] || (res.status >= 500
      ? Copy.text("ui.the.server.couldnt.complete.this")
      : usable ? detail : Copy.text("ui.couldnt.complete.this.action.please"));
    recordError(`${options.method || "GET"} ${path.split("?")[0]} ${res.status}: ${message}`);
    const err = new Error(message);
    err.status = res.status;
    err.body = data;
    throw err;
  }
  return data;
}

export const api = {
  filterItems: (q) => req(`/api/filter-items?${new URLSearchParams({ q })}`),
  recipes: (params = {}) => {
    const q = new URLSearchParams();
    if (params.q) q.set("q", params.q);
    if (params.tag) q.set("tag", params.tag);
    if (params.limit) q.set("limit", String(params.limit));
    if (params.offset) q.set("offset", String(params.offset));
    if (params.hidden) q.set("hidden", "true");
    const qs = q.toString();
    return req(`/api/recipes${qs ? `?${qs}` : ""}`);
  },
  recipe: (id) => req(`/api/recipes/${id}`),
  support: () => req("/api/support"),
  createRecipe: (body) => req("/api/recipes", { method: "POST", body: JSON.stringify(body) }),
  importRecipe: (url) => req("/api/recipes/import", { method: "POST", body: JSON.stringify({ url }) }),
  deleteRecipe: (id) => req(`/api/recipes/${id}`, { method: "DELETE" }),
  tags: () => req("/api/tags"),
  plan: () => req("/api/plans/current"),
  plans: () => req("/api/plans"),
  suggestedRecipes: () => req("/api/suggestions/recipes"),
  suggestionCapabilities: () => req("/api/suggestions/capabilities"),
  pendingSuggestion: () => req("/api/suggestions/current"),
  decideSuggestion: (id, decision) => req(`/api/plans/${id}/decision/${decision}`, { method: "POST" }),
  sendFeedback: (kind, note, screenshots = [], screen = "settings") =>
    req("/api/feedback", { method: "POST", body: JSON.stringify({ kind, note, screen, screenshots, ...trail() }) }),
  feedbackList: () => req("/api/dev/feedback"),
  setFeedbackStatus: (id, status) => req(`/api/dev/feedback/${id}/status`, { method: "PUT", body: JSON.stringify({ status }) }),
  // A crash the app caught. Nobody typed it, so it must never raise an error of its own:
  // a failed report would be a second crash on top of the screen already apologizing.
  reportCrash: (body) =>
    req("/api/client-errors", { method: "POST", body: JSON.stringify({ ...body, ...trail() }) })
      .catch(() => ({ ok: false })),
  reportRecipe: (id, reason, note) => req(`/api/recipes/${id}/report`, { method: "POST", body: JSON.stringify({ reason, note }) }),
  reportGroceryLine: (id, reason, note) => req(`/api/grocery/lines/${id}/report`, { method: "POST", body: JSON.stringify({ reason, note }) }),
  reportPlan: (id, note) => req(`/api/plans/${id}/report`, { method: "POST", body: JSON.stringify({ note }) }),
  resizeSuggestion: (id, count) => req(`/api/plans/${id}/resize`, { method: "POST", body: JSON.stringify({ meal_count: count }) }),
  swapOptions: (id, slot, q = "") => req(`/api/plans/${id}/swap-options/${slot}?${new URLSearchParams({ q })}`),
  swapSuggestion: (id, slot, recipeId) => req(`/api/plans/${id}/swap/${slot}`, { method: "POST", body: JSON.stringify(recipeId ? { recipe_id: recipeId } : {}) }),
  deletePlan: (id) => req(`/api/plans/${id}`, { method: "DELETE" }),
  createPlan: (body) => req("/api/plans", { method: "POST", body: JSON.stringify(body) }),
  putSlots: (planId, slots) =>
    req(`/api/plans/${planId}/slots`, { method: "PUT", body: JSON.stringify({ slots }) }),
  patchSlot: (slotId, body) =>
    req(`/api/slots/${slotId}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteSlot: (slotId) => req(`/api/slots/${slotId}`, { method: "DELETE" }),
  grocery: (planId) => req(`/api/plans/${planId}/grocery`),
  rebuildGrocery: (planId) => req(`/api/plans/${planId}/grocery`, { method: "POST", cacheAs: `/api/plans/${planId}/grocery` }),
  addGroceryLine: (planId, body) =>
    req(`/api/plans/${planId}/grocery/lines`, { method: "POST", body: JSON.stringify(body) }),
  patchGrocery: (lineId, body) =>
    req(`/api/grocery/lines/${lineId}`, { method: "PATCH", body: JSON.stringify(body) }),
  groceryItems: (q = "", limit = 12) => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    p.set("limit", String(limit));
    return req(`/api/grocery-items?${p}`);
  },
  placements: () => req("/api/grocery/places"),
  setPlacement: (body) => req("/api/grocery/places", { method: "PUT", body: JSON.stringify(body) }),
  pantry: () => req("/api/pantry"),
  pantryCatalog: () => req("/api/pantry/catalog"),
  putPantry: (items) => req("/api/pantry", { method: "PUT", body: JSON.stringify({ items }) }),
  upsertPantry: (body) => req("/api/pantry/items", { method: "POST", body: JSON.stringify(body) }),
  patchPantry: (id, body) =>
    req(`/api/pantry/items/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deletePantry: (id) => req(`/api/pantry/items/${id}`, { method: "DELETE" }),
  overrides: () => req("/api/overrides"),
  addOverride: (body) => req("/api/overrides", { method: "POST", body: JSON.stringify(body) }),
  deleteOverride: (id) => req(`/api/overrides/${id}`, { method: "DELETE" }),
  prep: (planId) => req(`/api/plans/${planId}/prep`),
  rateMeal: (recipeId, rating) =>
    req(`/api/recipes/${recipeId}/rating`, { method: "PUT", body: JSON.stringify({ rating }) }),
  ratePrepStep: (body) => req(`/api/prep/feedback`, { method: "PUT", body: JSON.stringify(body) }),
  ratePrepTask: (id, body) => req(`/api/prep/${id}/feedback`, { method: "PUT", body: JSON.stringify(body) }),
  missingPrep: (planId) => req(`/api/plans/${planId}/prep/missing`),
  setMissingPrep: (planId, body) =>
    req(`/api/plans/${planId}/prep/missing`, { method: "PUT", body: JSON.stringify(body) }),
  patchPrep: (id, done) =>
    req(`/api/prep/${id}`, { method: "PATCH", body: JSON.stringify({ done }) }),
  checkPrepItem: (id, body) =>
    req(`/api/prep/${id}/steps`, { method: "PUT", body: JSON.stringify(body) }),
  addRecipePhoto: (id, photo_data) =>
    req(`/api/recipes/${id}/photos`, { method: "POST", body: JSON.stringify({ photo_data }) }),
  setRecipePrimaryPhoto: (id, path) =>
    req(`/api/recipes/${id}/photos/primary`, { method: "PUT", body: JSON.stringify({ path }) }),
  setRecipePhotoCredit: (id, path, credit) =>
    req(`/api/recipes/${id}/photos/credit`, { method: "PUT", body: JSON.stringify({ path, credit }) }),
  deleteRecipePhoto: (id, path) =>
    req(`/api/recipes/${id}/photos`, { method: "DELETE", body: JSON.stringify({ path }) }),
  patchRecipe: (id, body) =>
    req(`/api/recipes/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  restoreRecipe: (id) => req(`/api/recipes/${id}/edit`, { method: "DELETE" }),
  // Admin: take a catalog recipe out of the app (on) or bring it back. Never deletes it.
  retireRecipe: (id, on, comingSoon = false, dev_notes) =>
    req(`/api/recipes/${id}/retired`, { method: "PUT", body: JSON.stringify({ on, coming_soon: comingSoon, dev_notes }) }),
  favorite: (id, on) =>
    req(`/api/recipes/${id}/favorite`, { method: "PUT", body: JSON.stringify({ on }) }),
  reviewRecipe: (id, on, dev_notes) =>
    req(`/api/recipes/${id}/reviewed`, { method: "PUT", body: JSON.stringify({ on, dev_notes }) }),
  hideRecipe: (id, on) =>
    req(`/api/recipes/${id}/hidden`, { method: "PUT", body: JSON.stringify({ on }) }),
  tryLater: (id, on) =>
    req(`/api/recipes/${id}/try`, { method: "PUT", body: JSON.stringify({ on }) }),
  putDevNotes: (id, text) =>
    req(`/api/recipes/${id}/dev-notes`, { method: "PUT", body: JSON.stringify({ text }) }),
  ingredientReview: () => req("/api/dev/ingredient-review"),
  flaggedRecipes: (checkMeasurements = false) => req(
    `/api/dev/ingredient-review/flagged${checkMeasurements ? "?check_measurements=true" : ""}`
  ),
  recipeDrafts: () => request("/api/admin/recipe-drafts"),
  adminIngredients: () => request("/api/admin/ingredients"),
  saveAdminIngredient: (item, key) => request(key ? `/api/admin/ingredients?key=${encodeURIComponent(key)}` : "/api/admin/ingredients",
    { method: key ? "PUT" : "POST", body: JSON.stringify(item) }),
  removeAdminIngredient: (key) => request(`/api/admin/ingredients?key=${encodeURIComponent(key)}`, { method: "DELETE" }),
  combineAdminIngredients: (key, target_key, source_keys = []) => request(`/api/admin/ingredients/combine?key=${encodeURIComponent(key)}`,
    { method: "POST", body: JSON.stringify({ target_key, source_keys }) }),
  recipeDraft: (key) => request(`/api/admin/recipe-drafts/${encodeURIComponent(key)}`),
  saveRecipeDraft: (key, body) =>
    request(`/api/admin/recipe-drafts/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify(body) }),
  recipeWorkflow: (id, body) =>
    req(`/api/recipes/${id}/workflow`, { method: "PUT", body: JSON.stringify(body) }),
  putIngredientReviewNotes: (groupId, notes) =>
    req(`/api/dev/ingredient-review/${groupId}/notes`, {
      method: "PUT",
      body: JSON.stringify({ notes }),
    }),
  putIngredientReviewAnswer: (groupId, body) =>
    req(`/api/dev/ingredient-review/${groupId}/answer`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  putIngredientReviewAudit: (groupId, body) =>
    req(`/api/dev/ingredient-review/${groupId}/audit`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  putIngredientReviewAuditResolution: (groupId, resolution) =>
    req(`/api/dev/ingredient-review/${groupId}/audit-resolution`, {
      method: "PUT",
      body: JSON.stringify({ resolution }),
    }),
  household: () => req("/api/household"),
  agreeToPrivacy: () => req("/api/privacy/agree", {
    method: "POST", body: JSON.stringify({ privacy_version: Copy.text("privacy.version") }),
  }),
  patchGroceryPrefs: async (body) => {
    const saved = await req("/api/household/grocery", { method: "PATCH", body: JSON.stringify(body) });
    cachePut("/api/household", saved);
    return saved;
  },
  putHousehold: (body) => req("/api/household", { method: "PUT", body: JSON.stringify(body) }),
  templates: () => req("/api/templates"),
  auth: {
    status: () => req("/api/auth/status"),
    me: () => req("/api/auth/me"),
    signup: (body) => req("/api/auth/signup", { method: "POST", body: JSON.stringify(body) }),
    login: (body) => req("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
    removeRecoveryEmail: (body) =>
      req("/api/auth/remove-recovery-email", { method: "POST", body: JSON.stringify(body) }),
    forgotPassword: (body) =>
      req("/api/auth/forgot-password", { method: "POST", body: JSON.stringify(body) }),
    resetPassword: (body) =>
      req("/api/auth/reset-password", { method: "POST", body: JSON.stringify(body) }),
    logout: () => req("/api/auth/logout", { method: "POST" }),
    logoutEverywhere: () => req("/api/auth/logout-everywhere", { method: "POST" }),
    deleteAccount: (body) =>
      req("/api/auth/delete-account", { method: "POST", body: JSON.stringify(body) }),
    changePassword: (body) =>
      req("/api/auth/change-password", { method: "POST", body: JSON.stringify(body) }),
    verifyEmail: (body) =>
      req("/api/auth/verify-email", { method: "POST", body: JSON.stringify(body) }),
    confirmEmail: (body) =>
      req("/api/auth/confirm-email", { method: "POST", body: JSON.stringify(body) }),
    useUsername: (body) =>
      req("/api/auth/use-username", { method: "POST", body: JSON.stringify(body) }),
  },
  exportData: () => req("/api/household/export"),
  clearData: (kinds) => req("/api/data/clear", { method: "POST", body: JSON.stringify({ kinds }) }),
  deleteGuestKitchen: () => req("/api/guest/delete-kitchen", { method: "POST" }),
  householdMembers: () => req("/api/household/members"),
  removeHouseholdMember: (userId) =>
    req(`/api/household/members/${userId}`, { method: "DELETE" }),
  leaveHousehold: () => req("/api/household/leave", { method: "POST" }),
  reviewJoin: (token, credentials) => req(credentials ? "/api/household/accept-invite/review" : "/api/household/join/review",
    { method: "POST", body: JSON.stringify({ token, ...credentials }) }),
  joinHousehold: (token, choices) => req("/api/household/join", { method: "POST", body: JSON.stringify({ token, ...choices }) }),
  deleteHousehold: (password) => req("/api/household/delete", { method: "POST", body: JSON.stringify({ password }) }),
  householdRole: (id, role) => req(`/api/household/members/${id}/role`, { method: "PUT", body: JSON.stringify({ role }) }),
  createHouseholdInvite: () => req("/api/household/invites", { method: "POST" }),
  previewInvite: (token) => req(`/api/household/invites/${token}`),
  acceptInvite: (body) =>
    req("/api/household/accept-invite", { method: "POST", body: JSON.stringify(body) }),
};

export function photoSrc(path) {
  if (!path) return "";
  if (/^https?:\/\//i.test(path)) return path; // an imported recipe's photo link (fallback)
  return path.startsWith("/") ? path : `/${path}`;
}
