import { useState } from "react";
import { api } from "./api.js";
import { Copy } from "./Copy.js";
import { go } from "./nav.js";
import { PrivacySummary } from "./PrivacySummary.jsx";

/**
 * First-open privacy sheet over the faded app. Shows until this guest kitchen (or account)
 * agrees to the current privacy version. "I understand, continue" is the agreement.
 * Same sheet as iOS PrivacyAgreementView and Android PrivacyAgreement.
 */
export function PrivacyAgreement({ signedIn, onAgreed }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function agree() {
    setErr("");
    setBusy(true);
    try {
      await api.agreeToPrivacy();
      onAgreed();
    } catch (e) {
      setErr((e.body && e.body.message) || e.message || Copy.text("ui.something.went.wrong"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="privacy-scrim" role="dialog" aria-modal="true" aria-labelledby="privacy-agree-title">
      <div className="privacy-sheet privacy-agreement">
        <div className="brand auth-brand">{Copy.text("app.name")}</div>
        <h1 id="privacy-agree-title" className="auth-title">{Copy.text("privacy.agree.title")}</h1>
        <p className="privacy-agreement-intro">{Copy.text(signedIn ? "privacy.agree.updated" : "privacy.agree.guest")}</p>

        <div className="privacy-agreement-body">
          <PrivacySummary compact />
          <div className="privacy-agreement-actions">
            {!signedIn && <p className="privacy-device-note">{Copy.text("privacy.agree.device")}</p>}
            {err && <p className="banner err" role="alert">{err}</p>}
            <button type="button" className="btn-primary block" disabled={busy} onClick={agree}>
              {Copy.text("privacy.agree.button")}
            </button>
            <p className="help privacy-fine">{Copy.text("privacy.agree.fine")}</p>
            <div className="privacy-links adaptive-actions">
              <button type="button" className="text-link" onClick={() => go("/privacy")}>
                {Copy.text("privacy.link")}
              </button>
              {!signedIn && (
                <button type="button" className="text-link" onClick={() => go("/login")}>
                  {Copy.text("privacy.agree.account")}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
