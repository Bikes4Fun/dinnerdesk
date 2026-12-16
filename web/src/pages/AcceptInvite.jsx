import { useJoinReview } from "./JoinReview.jsx";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Copy } from "../Copy.js";
import { go } from "../nav.js";
import { PasswordField } from "../PasswordField.jsx";

function friendlyError(e) {
  return (e && e.body && e.body.message) || (e && e.message) || Copy.text("ui.something.went.wrong");
}

export function AcceptInvite({ token, onAuthed }) {
  const join = useJoinReview();
  const [signedIn, setSignedIn] = useState(false);
  const [existing, setExisting] = useState(false);
  const [preview, setPreview] = useState(null);
  const [previewErr, setPreviewErr] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [agreed, setAgreed] = useState(false);

  useEffect(() => {
    api.auth.status().then((s) => setSignedIn(s.authenticated)).catch(() => {});
    api.previewInvite(token).then(setPreview).catch((e) => setPreviewErr(friendlyError(e)));
  }, [token]);

  async function submit(e) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      if (signedIn || existing) {
        const credentials = signedIn ? undefined : { email, password, existing: true };
        if (!join.choices) return await join.preview(token, credentials);
        if (signedIn) await api.joinHousehold(token, join.choices);
        else await api.acceptInvite({ token, ...credentials, ...join.choices });
      } else await api.acceptInvite({
        token, email, password, agreed_privacy: agreed, privacy_version: Copy.text("privacy.version"),
      });
      const me = await api.auth.me();
      onAuthed(me);
    } catch (e) {
      join.reset();
      setErr(friendlyError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app is-auth">
      <section className="screen auth-screen">
        <div className="scroll pad auth-pad">
          <div className="brand auth-brand">{Copy.text("app.name")}</div>

          {previewErr ? (
            <p className="banner err">{previewErr}</p>
          ) : !preview ? (
            <p className="help">Loading invite…</p>
          ) : (
            <>
              <h1 className="auth-title">Join {preview.household_name}</h1>
              <p className="privacy-note">{Copy.text("privacy.join.note")}</p>
              {err ? <p className="banner err">{err}</p> : null}
              <form onSubmit={submit} onInput={(e) => { if (["email", "password"].includes(e.target.id)) join.reset(); }}>
                {!signedIn && <>
                <label className="block-label" htmlFor="email">
                  Your email or a username
                </label>
                <input
                  id="email"
                  className="field"
                  type="text"
                  required
                  autoCapitalize="none"
                  spellCheck={false}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="username"
                />
                {email.trim() && !email.includes("@") && (
                  <p className="banner warn">{Copy.text("ui.no.email.means.no.password")}</p>
                )}
                <label className="block-label" htmlFor="password">
                  {existing ? "Password" : "Choose a password"}
                </label>
                <PasswordField
                  id="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete={existing ? "current-password" : "new-password"}
                />
                <p className="help">{Copy.text("ui.at.least.8.characters")}</p>
                </>}
                {!signedIn && !existing && (
                  <>
                    <label className="agree-check">
                      <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
                      <span>{Copy.text("privacy.signup.checkbox")}</span>
                    </label>
                    <button type="button" className="text-link" onClick={() => go("/privacy")}>
                      {Copy.text("privacy.agree.read")}
                    </button>
                  </>
                )}
                {join.panel}
                <button type="submit" className="btn-primary block" disabled={busy || (!signedIn && !existing && !agreed)}>
                  {busy ? "Please wait…" : (signedIn || existing) && !join.choices ? "Review household changes" : `Join ${preview.household_name}`}
                </button>
              </form>
              {!signedIn && (
                <button type="button" className="text-link" onClick={() => { join.reset(); setExisting(!existing); setErr(""); }}>
                  {existing ? "New to Dinner Desk? Create an account" : "Already have an account? Sign in to join"}
                </button>
              )}
            </>
          )}
        </div>
      </section>
    </div>
  );
}
