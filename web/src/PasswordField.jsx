import { useState } from "react";
import { Copy } from "./Copy.js";

/** Password input with a control to show or hide what was typed. */
export function PasswordField({ id, className = "field", ...props }) {
  const [show, setShow] = useState(false);
  return (
    <div className="password-field">
      <input id={id} className={className} {...props} type={show ? "text" : "password"} />
      <button
        type="button"
        className="password-toggle"
        aria-label={Copy.text(show ? "ui.hide.password" : "ui.show.password")}
        aria-pressed={show}
        onClick={() => setShow((value) => !value)}
      >
        <Eye open={show} />
      </button>
    </div>
  );
}

function Eye({ open }) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      {open ? (
        <>
          <path d="M3 3l18 18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          <path d="M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 5.2A10.8 10.8 0 0 1 12 5c5 0 9.3 3.1 11 7a11.8 11.8 0 0 1-4.6 5.4M6.1 6.1C4 7.4 2.4 9.3 1.4 12c1.7 3.9 6 7 10.6 7 1.2 0 2.3-.2 3.4-.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </>
      ) : (
        <>
          <path d="M1.5 12S5.5 5 12 5s10.5 7 10.5 7-4 7-10.5 7S1.5 12 1.5 12z" fill="none" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="12" cy="12" r="3" fill="none" stroke="currentColor" strokeWidth="1.8" />
        </>
      )}
    </svg>
  );
}
