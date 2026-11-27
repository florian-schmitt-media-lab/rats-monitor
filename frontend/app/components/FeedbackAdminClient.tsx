"use client";
// analytics: Feedback-Verwaltung für den Betreiber, keine Redaktionsnutzung

// Feedback-Übersicht (Client-Teil von /feedback). Zeigt alle gesammelten
// Redakteur-Feedbacks: Nachricht, Absender, Debug-Kontext (URL, Filter,
// Trefferzahlen, Browser, Breadcrumbs) und — falls vorhanden — den Screenshot
// (Thumbnail → Lightbox groß). Einzelne Feedbacks lassen sich hart löschen
// oder als behandelt markieren: behandelte rutschen unter die offenen, sind
// ausgegraut und auf eine Zeile eingeklappt (Klick klappt sie wieder auf).

import { useState } from "react";
import { Check, ChevronDown, ChevronRight, RotateCcw, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { FEEDBACK_TYPE_LABEL, sortOpenFirst } from "@/lib/feedback-record";
import type { StoredFeedback } from "@/lib/feedback-record";
import { mailZeilen, type Breadcrumb } from "@/lib/feedback-email";
import { reportError } from "@/lib/error-reporting/reporter";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { safeHttpUrl } from "@/lib/safe-url";
import { PRIVAT } from "@/lib/analytics/posthog-config";

const DATE_FMT = new Intl.DateTimeFormat("de-DE", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/Berlin",
});

function fmtDate(iso: string | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : DATE_FMT.format(d);
}

function screenshotUrl(f: StoredFeedback): string | null {
  if (!f.screenshotExt) return null;
  return `/api/feedback-admin/${encodeURIComponent(f.id)}/screenshot?ext=${f.screenshotExt}`;
}

export default function FeedbackAdminClient({ items }: { items: StoredFeedback[] }) {
  const router = useRouter();
  const [list, setList] = useState(items);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<{ id: string; text: string } | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);
  // Behandelte, die der Admin gerade aufgeklappt hat (nur Ansichtszustand).
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [lightbox, setLightbox] = useState<{ url: string; label: string } | null>(null);

  async function handleDelete(f: StoredFeedback) {
    if (!window.confirm("Dieses Feedback endgültig löschen?")) return;
    setDeletingId(f.id);
    setError(null);
    addBreadcrumb("action", "feedback-delete", { id: f.id });
    try {
      const res = await fetch(`/api/feedback-admin/${encodeURIComponent(f.id)}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error(`delete failed: ${res.status}`);
      setList((prev) => prev.filter((x) => x.id !== f.id));
      router.refresh(); // Server-Liste neu ziehen (falls parallel etwas dazukam).
    } catch (err) {
      reportError(err, { action: "feedback-delete", id: f.id });
      setError({ id: f.id, text: "Löschen fehlgeschlagen. Bitte erneut versuchen." });
    } finally {
      setDeletingId(null);
    }
  }

  async function handleToggleHandled(f: StoredFeedback) {
    const handled = !f.handledAt;
    setTogglingId(f.id);
    setError(null);
    addBreadcrumb("action", handled ? "feedback-handled" : "feedback-reopen", { id: f.id });
    try {
      const res = await fetch(`/api/feedback-admin/${encodeURIComponent(f.id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ handled }),
      });
      if (!res.ok) throw new Error(`toggle handled failed: ${res.status}`);
      const data = (await res.json()) as { handledAt: string | null };
      setList((prev) =>
        prev.map((x) => {
          if (x.id !== f.id) return x;
          const next = { ...x };
          if (data.handledAt) next.handledAt = data.handledAt;
          else delete next.handledAt;
          return next;
        }),
      );
      setExpanded((prev) => {
        const next = new Set(prev);
        next.delete(f.id);
        return next;
      });
    } catch (err) {
      reportError(err, { action: "feedback-toggle-handled", id: f.id });
      setError({ id: f.id, text: "Speichern fehlgeschlagen. Bitte erneut versuchen." });
    } finally {
      setTogglingId(null);
    }
  }

  function toggleExpanded(id: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const sorted = sortOpenFirst(list);
  const offene = sorted.filter((f) => !f.handledAt);
  const behandelte = sorted.filter((f) => f.handledAt);

  // Eine Karte; behandelte ohne Aufklapp-Wunsch als einzeilige Zeile.
  function renderCard(f: StoredFeedback) {
    const shot = screenshotUrl(f);
    const handled = Boolean(f.handledAt);

    if (handled && !expanded.has(f.id)) {
      return (
        <li key={f.id} className="fbadmin-card is-handled is-collapsed">
          <button
            type="button"
            className="fbadmin-collapsed"
            onClick={() => toggleExpanded(f.id)}
            aria-expanded={false}
            title="Aufklappen"
          >
            <ChevronRight className="ic" aria-hidden="true" />
            <span className="fbadmin-date">{fmtDate(f.receivedAt)}</span>
            {f.type && (
              <span className="fbadmin-badge">{FEEDBACK_TYPE_LABEL[f.type] ?? f.type}</span>
            )}
            <span className="fbadmin-collapsed-msg">{firstLine(f.message)}</span>
          </button>
          <HandledButton
            f={f}
            busy={togglingId === f.id}
            onClick={() => handleToggleHandled(f)}
          />
          {error?.id === f.id && (
            <div className="fbadmin-err" role="alert">
              {error.text}
            </div>
          )}
        </li>
      );
    }

    return (
      <li key={f.id} className={`fbadmin-card${handled ? " is-handled" : ""}`}>
        <div className="fbadmin-card-top">
          <div className="fbadmin-meta">
            <span className="fbadmin-date">{fmtDate(f.receivedAt)}</span>
            {/* Automatisch geloggte Zusammenfassungs-Vorgaenge (erstmals
                erstellt bzw. neu erstellt) vom echten Redakteur-Feedback
                unterscheidbar. Das Etikett kommt aus der Zuordnung in
                feedback-record, damit ein neuer Typ nicht still als
                normales Feedback durchrutscht. */}
            {f.type && (
              <span className="fbadmin-badge">{FEEDBACK_TYPE_LABEL[f.type] ?? f.type}</span>
            )}
            <Sender f={f} />
          </div>
          <div className="fbadmin-actions">
            {handled && (
              <button
                type="button"
                className="fbadmin-fold"
                onClick={() => toggleExpanded(f.id)}
                aria-expanded={true}
                title="Einklappen"
                aria-label="Einklappen"
              >
                <ChevronDown className="ic" aria-hidden="true" />
              </button>
            )}
            <HandledButton
              f={f}
              busy={togglingId === f.id}
              onClick={() => handleToggleHandled(f)}
            />
            <button
              type="button"
              className="fbadmin-del"
              onClick={() => handleDelete(f)}
              disabled={deletingId === f.id}
            >
              {deletingId === f.id ? "Lösche…" : "Löschen"}
            </button>
          </div>
        </div>

        {f.handledAt && (
          <p className="fbadmin-handled-note">Behandelt am {fmtDate(f.handledAt)}</p>
        )}

        <div className="fbadmin-msg">{f.message}</div>

        {f.mail && (
          <div className="fbadmin-detail-grid fbadmin-mail">
            {mailZeilen(f.mail).map(([k, v], i) => (
              <div className="fbadmin-kv" key={i}>
                <span className="fbadmin-k">{k}</span>
                <span className="fbadmin-break">{v}</span>
              </div>
            ))}
            {f.mail.mailId && !f.mail.abzugFehlt && (
              <a
                className="fbadmin-link"
                href={`/api/feedback-admin/${encodeURIComponent(f.id)}/mail`}
                target="_blank"
                rel="noreferrer"
              >
                Mail ansehen, wie sie verschickt wurde
              </a>
            )}
          </div>
        )}

        {shot && (
          <button
            type="button"
            className="fbadmin-shot"
            onClick={() => setLightbox({ url: shot, label: f.message })}
            title="Bildschirmfoto vergrößern"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={shot} alt="Bildschirmfoto" loading="lazy" />
          </button>
        )}

        {error?.id === f.id && (
          <div className="fbadmin-err" role="alert">
            {error.text}
          </div>
        )}

        <FeedbackDetails f={f} />
      </li>
    );
  }

  async function handleLogout() {
    addBreadcrumb("action", "feedback-logout");
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } catch (err) {
      reportError(err, { action: "feedback-logout" });
    } finally {
      window.location.href = "/login";
    }
  }

  return (
    <main className="fbadmin-wrap">
      <header className="fbadmin-head">
        <div>
          <h1 className="fbadmin-title">Feedback</h1>
          <p className="fbadmin-count">
            {list.length === 0
              ? "Noch kein Feedback"
              : behandelte.length === 0
                ? `${list.length} ${list.length === 1 ? "Eintrag" : "Einträge"}`
                : `${offene.length} offen · ${behandelte.length} behandelt`}
          </p>
        </div>
        <button type="button" className="annot-btn" onClick={handleLogout}>
          Abmelden
        </button>
      </header>

      {list.length === 0 ? (
        <div className="fbadmin-empty">
          Hier erscheinen die über den „Feedback geben"-Button gesendeten Rückmeldungen.
        </div>
      ) : (
        <ul className="fbadmin-list">
          {offene.map(renderCard)}
          {behandelte.length > 0 && (
            <li key="__behandelt" className="fbadmin-divider">
              Behandelt ({behandelte.length})
            </li>
          )}
          {behandelte.map(renderCard)}
        </ul>
      )}

      {lightbox && (
        <div className="fblightbox" onClick={() => setLightbox(null)}>
          <button
            type="button"
            className="fblightbox-close"
            aria-label="Schließen"
            title="Schließen"
            onClick={() => setLightbox(null)}
          >
            <X className="ic" aria-hidden="true" />
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={lightbox.url} alt="Bildschirmfoto (groß)" onClick={(e) => e.stopPropagation()} />
        </div>
      )}
    </main>
  );
}

function HandledButton({
  f,
  busy,
  onClick,
}: {
  f: StoredFeedback;
  busy: boolean;
  onClick: () => void;
}) {
  const handled = Boolean(f.handledAt);
  return (
    <button type="button" className="fbadmin-handle" onClick={onClick} disabled={busy}>
      {handled ? (
        <RotateCcw className="ic" aria-hidden="true" />
      ) : (
        <Check className="ic" aria-hidden="true" />
      )}
      {busy ? "Speichere…" : handled ? "Wieder öffnen" : "Erledigt"}
    </button>
  );
}

// Erste nichtleere Zeile der Nachricht für die eingeklappte Zeile; das Kürzen
// auf Breite übernimmt CSS (text-overflow).
function firstLine(message: string): string {
  return (message || "").split("\n").find((l) => l.trim())?.trim() ?? "";
}

function Sender({ f }: { f: StoredFeedback }) {
  const name = (f.name || "").trim();
  const email = (f.email || "").trim();
  if (!name && !email) return <span className="fbadmin-anon">anonym</span>;
  return (
    <span className="fbadmin-sender">
      {name && <strong>{name}</strong>}
      {name && email && " · "}
      {email && (
        <a href={`mailto:${email}`} className={`fbadmin-link ${PRIVAT}`}>
          {email}
        </a>
      )}
    </span>
  );
}

// Eine Debug-Zeile mit URL: als klickbarer Link, aber nur für http(s) (Schutz
// vor javascript:-URLs im angreifer-kontrollierten Feld) — sonst als Klartext.
function UrlRow({ label, value }: { label: string; value: string }) {
  const href = safeHttpUrl(value);
  return (
    <div className="fbadmin-kv">
      <span className="fbadmin-k">{label}</span>
      {href ? (
        <a className="fbadmin-link fbadmin-break" href={href} target="_blank" rel="noreferrer">
          {value}
        </a>
      ) : (
        <span className="fbadmin-break">{value}</span>
      )}
    </div>
  );
}

function FeedbackDetails({ f }: { f: StoredFeedback }) {
  const filters = Array.isArray(f.filters) ? f.filters.filter((x) => x && x.trim()) : [];
  const browserRows: Array<[string, string]> = [];
  if (f.userAgent) browserRows.push(["User-Agent", f.userAgent]);
  if (f.viewport) browserRows.push(["Viewport", `${f.viewport.width} × ${f.viewport.height}`]);
  if (f.screen) browserRows.push(["Screen", `${f.screen.width} × ${f.screen.height}`]);
  if (f.locale) browserRows.push(["Locale", f.locale]);
  if (f.timezone) browserRows.push(["Timezone", f.timezone]);
  if (f.connection) browserRows.push(["Connection", f.connection]);
  if (f.referrer) browserRows.push(["Referrer", f.referrer]);
  if (f.environment) browserRows.push(["Env", f.environment]);
  if (f.build?.commitSha) browserRows.push(["Commit", f.build.commitSha.slice(0, 7)]);

  return (
    <details className="fbadmin-details">
      <summary>Debug-Informationen</summary>

      <div className="fbadmin-detail-grid">
        {f.url && <UrlRow label="URL" value={f.url} />}
        {f.shareUrl && f.shareUrl !== f.url && (
          <UrlRow label="Geteilter Filter" value={f.shareUrl} />
        )}

        <div className="fbadmin-kv">
          <span className="fbadmin-k">Filter</span>
          <span>
            {filters.length ? (
              <ul className="fbadmin-filters">
                {filters.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            ) : (
              <span className="fbadmin-anon">Keine Filter aktiv</span>
            )}
            {f.counts && (
              <span className="fbadmin-counts">
                {f.counts.shown} von {f.counts.total} angezeigt
              </span>
            )}
          </span>
        </div>

        {browserRows.length > 0 && (
          <div className="fbadmin-kv">
            <span className="fbadmin-k">Browser</span>
            <table className="fbadmin-browser">
              <tbody>
                {browserRows.map(([k, v]) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td className="fbadmin-break">{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {f.breadcrumbs && f.breadcrumbs.length > 0 && (
          <div className="fbadmin-kv">
            <span className="fbadmin-k">Breadcrumbs ({f.breadcrumbs.length})</span>
            <Breadcrumbs crumbs={f.breadcrumbs} />
          </div>
        )}
      </div>
    </details>
  );
}

function Breadcrumbs({ crumbs }: { crumbs: Breadcrumb[] }) {
  return (
    <ol className="fbadmin-crumbs">
      {crumbs.map((b, i) => {
        const time = Number.isFinite(b.t) ? new Date(b.t).toISOString().slice(11, 19) : "";
        const data =
          b.data && Object.keys(b.data).length > 0 ? safeShort(b.data) : "";
        return (
          <li key={i}>
            <span className="fbadmin-crumb-time">{time}</span>
            <span className={`fbadmin-crumb-type crumb-${b.type}`}>{b.type}</span>
            <span className="fbadmin-crumb-msg">
              {b.message}
              {data && <span className="fbadmin-crumb-data"> {data}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function safeShort(data: Record<string, unknown>): string {
  try {
    const s = JSON.stringify(data);
    return s.length > 160 ? s.slice(0, 159) + "…" : s;
  } catch {
    return "";
  }
}
