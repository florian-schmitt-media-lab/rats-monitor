"use client";
// analytics: Passwort-Zugang zu /feedback und /statistik, keine Redaktionsnutzung

// Login-Seite für den passwortgeschützten Feedback-Admin-Bereich (/feedback).
// Bewusst schlicht und im App-Design (kein Tailwind, Tokens aus globals.css).

import { useState, FormEvent } from "react";
import { reportError } from "@/lib/error-reporting/reporter";
import { safeNextPath } from "@/lib/safe-next-path";

export default function LoginPage() {
  const [password, setPassword] = useState("");
  // Standardmäßig an: 1Password trägt nur das Passwort ein, die Checkbox
  // bliebe sonst bei jedem Login aus.
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password, remember }),
      });
      if (res.ok) {
        // Zum ursprünglich angefragten Ziel zurück (proxy.ts hängt ?next an),
        // gegen die Allowlist validiert. Ohne/ungültig -> /feedback.
        const next = new URLSearchParams(window.location.search).get("next");
        window.location.href = safeNextPath(next);
      } else {
        const data = await res.json().catch(() => ({}));
        setError(data.error || "Falsches Passwort");
      }
    } catch (err) {
      reportError(err, { action: "login" });
      setError("Etwas ist schiefgelaufen. Bitte erneut versuchen.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="login-card">
        <h1 className="login-title">Ratsmonitor Feedback</h1>
        <p className="login-sub">Passwort eingeben, um fortzufahren.</p>

        <form onSubmit={handleSubmit}>
          <label className="login-label" htmlFor="password">Passwort</label>
          <input
            id="password"
            type="password"
            className="login-input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Passwort"
            autoFocus
            required
          />

          <label className="login-remember">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
            />
            Angemeldet bleiben
          </label>

          {error && <div className="login-error" role="alert">{error}</div>}

          <button type="submit" className="annot-btn is-primary login-submit" disabled={loading}>
            {loading ? "Anmelden…" : "Anmelden"}
          </button>
        </form>
      </div>
    </div>
  );
}
