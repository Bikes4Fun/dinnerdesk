import { go } from "./nav.js";

const TABS = [
  ["catalog", "Catalog", "/settings/ingredient-catalog"],
  ["review", "Review", "/settings/ingredient-catalog/review"],
];

export function IngredientAdminTabs({ current }) {
  return (
    <nav className="tabs" aria-label="Admin ingredients">
      {TABS.map(([id, label, path]) => (
        <a key={id} className={`tab-btn${current === id ? " is-on" : ""}`} href={path}
          aria-current={current === id ? "page" : undefined}
          onClick={event => { event.preventDefault(); go(path); }}>{label}</a>
      ))}
    </nav>
  );
}
