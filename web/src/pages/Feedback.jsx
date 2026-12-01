import { useState } from "react";
import { api } from "../api.js";
import { go } from "../nav.js";
import { Copy } from "../Copy.js";

// Ids match app/models.py FEEDBACK_KINDS.
const KINDS = [
  ["bug", Copy.text("ui.report.a.bug"), Copy.text("ui.something.broke.or.didnt.work")],
  ["feature", Copy.text("ui.suggest.a.feature"), "Something you wish Dinner Desk did."],
];
const PLACEHOLDER = {
  bug: Copy.text("ui.what.happened.and.what.did"),
  feature: "e.g. Let me plan lunches too, not just dinners.",
};

const MAX_SHOTS = 3;
const UNREADABLE_SHOT = "Couldn’t read the screenshot. Save it as a file, then choose it with Add a screenshot.";

// A screenshot as a JPEG data URL, at most 2000px on its long side, so phone screenshots stay
// well under the server's 5 MB limit.
function shrink(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    const fail = () => reject(new Error(UNREADABLE_SHOT));
    reader.onerror = reader.onabort = fail;
    reader.onload = () => {
      const img = new Image();
      img.onerror = fail;
      img.onload = () => {
        try {
          const scale = Math.min(1, 2000 / Math.max(img.width, img.height));
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(img.width * scale));
          canvas.height = Math.max(1, Math.round(img.height * scale));
          canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
          resolve(canvas.toDataURL("image/jpeg", 0.85));
        } catch {
          fail();
        }
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

function isScreenshotDrag(transfer) {
  return Array.from(transfer.types).some(type => type === "Files" || type === "text/uri-list");
}

function Header({ title, back }) {
  return (
    <header className="top sub">
      <button type="button" className="icon-btn" onClick={() => go(back)} aria-label="Back">
        ←
      </button>
      <h1>{title}</h1>
      <span />
    </header>
  );
}

/** "Report a bug or suggest a feature" (#145). Saved with the app and build that sent it. */
export function Feedback() {
  const [kind, setKind] = useState("bug");
  const [note, setNote] = useState("");
  const [shots, setShots] = useState([]);
  const [readingShots, setReadingShots] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState("");
  const [err, setErr] = useState("");

  async function addShots(files) {
    if (busy || readingShots) return;
    if (!files.length) {
      setErr(UNREADABLE_SHOT);
      return;
    }
    const toRead = files.slice(0, MAX_SHOTS - shots.length);
    if (!toRead.length) {
      setErr("You can attach up to three screenshots.");
      return;
    }
    setErr("");
    setReadingShots(true);
    const results = await Promise.allSettled(toRead.map(shrink));
    const added = results.filter(result => result.status === "fulfilled").map(result => result.value);
    setShots(cur => [...cur, ...added].slice(0, MAX_SHOTS));
    if (added.length < toRead.length) setErr(UNREADABLE_SHOT);
    setReadingShots(false);
  }

  function dropShots(e) {
    const transfer = e.dataTransfer;
    if (!transfer.files.length && !isScreenshotDrag(transfer)) return;
    e.preventDefault();
    const files = Array.from(transfer.files);
    addShots(files.length ? files : Array.from(transfer.items || [])
      .filter(item => item.kind === "file").map(item => item.getAsFile()).filter(Boolean));
  }

  function send(e) {
    e.preventDefault();
    if (!note.trim() || busy || readingShots) return;
    setBusy(true);
    setErr("");
    api
      .sendFeedback(kind, note.trim(), shots)
      .then(() => {
        setSent(kind);
        setNote("");
        setShots([]);
      })
      .catch((error) => setErr(error.message))
      .finally(() => setBusy(false));
  }

  return (
    <section className="screen">
      <Header title="Bugs & ideas" back="/more" />
      <div className="scroll pad">
        {err && <p className="banner err" role="alert">{err}</p>}
        {sent ? (
          <>
            <p className="banner ok" role="status">
              {sent === "bug" ? Copy.text("ui.thanks.well.look.into.it") : Copy.text("ui.thanks.for.the.idea.we")}
            </p>
            <button type="button" className="btn-secondary block" onClick={() => setSent("")}>
              Send another
            </button>
          </>
        ) : (
          <form className="feedback-form" onSubmit={send} onDrop={dropShots}
            onDragOver={e => { if (isScreenshotDrag(e.dataTransfer)) e.preventDefault(); }}>
            <fieldset>
              <legend className="block-label">{Copy.text("ui.whats.this.about")}</legend>
              {KINDS.map(([key, label, help]) => (
                <label key={key} className="feedback-kind">
                  <input type="radio" name="feedback-kind" value={key} checked={kind === key} onChange={() => setKind(key)} />
                  <span>
                    <strong>{label}</strong>
                    <small>{help}</small>
                  </span>
                </label>
              ))}
            </fieldset>
            <label className="block-label" htmlFor="feedback-note">
              {kind === "bug" ? Copy.text("ui.what.went.wrong") : Copy.text("ui.what.would.you.like")}
            </label>
            <textarea id="feedback-note" className="field" rows={5} maxLength={2000} value={note}
              placeholder={PLACEHOLDER[kind]} onChange={(e) => setNote(e.target.value)} />
            <div className="feedback-shots">
              {shots.map((src, i) => (
                <div key={i} className="feedback-shot">
                  <img src={src} alt={`Screenshot ${i + 1}`} />
                  <button type="button" aria-label={`Remove screenshot ${i + 1}`}
                    onClick={() => setShots((cur) => cur.filter((_, j) => j !== i))}>✕</button>
                </div>
              ))}
              {shots.length < MAX_SHOTS && (
                <label className="btn-secondary feedback-add-shot">
                  {shots.length ? Copy.text("ui.add.another.screenshot") : Copy.text("ui.add.a.screenshot.optional")}
                  <input type="file" accept="image/*" multiple className="accessible-file" disabled={busy || readingShots}
                    onChange={e => {
                      const input = e.currentTarget;
                      const files = Array.from(input.files);
                      if (files.length) addShots(files);
                      input.value = "";
                    }} />
                </label>
              )}
            </div>
            {readingShots ? <p className="help" role="status">Preparing screenshots…</p>
              : shots.length < MAX_SHOTS && <p className="help">You can also drop screenshots onto this form.</p>}
            <button type="submit" className="btn-primary block" disabled={busy || readingShots || !note.trim()}>
              {busy ? "Sending…" : "Send"}
            </button>
          </form>
        )}
      </div>
    </section>
  );
}
