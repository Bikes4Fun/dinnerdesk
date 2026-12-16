import { Copy } from "../Copy.js";
import { useState } from "react";
import { api } from "../api.js";

export function useJoinReview() {
  const [review, setReview] = useState(null);
  const [keep, setKeep] = useState(false);
  const [restore, setRestore] = useState([]);

  async function preview(token, credentials) {
    setKeep(false);
    setRestore([]);
    setReview(await api.reviewJoin(token, credentials));
  }

  const panel = review && (
    <section aria-label={Copy.text("join.review")}>
      <h2>Join {review.name}?</h2>
      <p>{review.summary}</p>
      {review.different && (
        <>
          <h3>{Copy.text("join.diet")}</h3>
          {review.suggested === review.current ? <p>Keep {review.current}, the stricter diet.</p> :
            <select className="field" aria-label={Copy.text("join.diet")} value={keep ? "keep" : "merge"}
              onChange={(e) => setKeep(e.target.value === "keep")}>
              <option value="merge">Use {review.suggested} (recommended)</option>
              <option value="keep">Keep {review.current}</option>
            </select>}
        </>
      )}
      {!!review.hidden.length && <>
        <p>{Copy.text("join.hidden")}</p>
        {review.hidden.map(({ id, name }) => (
          <label key={id} className="agree-check">
            <input type="checkbox" checked={restore.includes(id)}
              onChange={(e) => setRestore(e.target.checked ? [...restore, id] : restore.filter(x => x !== id))} />
            Bring back {name}
          </label>
        ))}
      </>}
      {!!review.passed.length && <details>
        <summary>{review.passed.length} liked meals someone passed on won’t be suggested</summary>
        <ul>{review.passed.map((name, i) => <li key={i}>{name}</li>)}</ul>
      </details>}
      <button type="button" className="text-link" onClick={() => setReview(null)}>{Copy.text("join.cancel")}</button>
    </section>
  );
  return { panel, preview, reset: () => setReview(null), choices: review && { revision: review.revision, keep, restore } };
}
