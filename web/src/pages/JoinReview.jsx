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
    <section aria-label="Review household changes">
      <h2>Join {review.name}?</h2>
      <p>{review.summary}</p>
      {review.different && (
        <>
          <h3>Household diet</h3>
          {review.suggested === review.current ? <p>Keep {review.current}, the stricter diet.</p> :
            <select className="field" aria-label="Household diet" value={keep ? "keep" : "merge"}
              onChange={(e) => setKeep(e.target.value === "keep")}>
              <option value="merge">Use {review.suggested} (recommended)</option>
              <option value="keep">Keep {review.current}</option>
            </select>}
        </>
      )}
      {!!review.hidden.length && <>
        <h3>Hidden in one kitchen, hearted in the other</h3>
        <p>Unchecked meals stay hidden.</p>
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
      <button type="button" className="text-link" onClick={() => setReview(null)}>Cancel review</button>
    </section>
  );
  return { panel, preview, reset: () => setReview(null), choices: review && { revision: review.revision, keep, restore } };
}
