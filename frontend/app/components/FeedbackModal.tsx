"use client";

// Feedback-Modal für Redakteure: Freitext + optional Name/E-Mail + optional ein
// annotierter Screenshot der aktuellen Ansicht. Sammelt beim Absenden möglichst
// viel Debug-Kontext (URL, teilbarer Filter-Link, aktive Filter, Browser,
// Breadcrumbs) und schickt alles an /api/feedback (Resend-Mail an den Entwickler).
//
// Ablauf (Zustandsmaschine): form → (Screenshot hinzufügen) → capturing
// [Modal ausgeblendet, Seite bedienbar: Nutzer scrollt/filtert] → (Aufnehmen)
// → annotating [AnnotationCanvas] → zurück zu form mit Screenshot-Thumbnail.
//
// Mail-Modus (`mailToken` gesetzt): geöffnet über den Knopf „Feedback zu dieser
// Mail geben" einer Abo-Mail (AppChrome liest `?feedback-mail=`). Der Dialog
// nennt die Mail, schickt das Token mit, und der Server hängt Empfänger, Abos
// und den Abzug der Mail an (lib/mail-feedback). Name, E-Mail und
// Bildschirmfoto fallen weg: wer schreibt, steht in der Session, und die Mail
// liegt als Abzug vor, ein Foto der Seite zeigte sie nicht.

import { useEffect, useRef, useState } from "react";
import { Camera, Check, Mail, X } from "lucide-react";
import AnnotationCanvas from "@/app/components/AnnotationCanvas";
import { captureViewport, SCREENSHOT_IGNORE_ATTR } from "@/lib/screenshot";
import { addBreadcrumb, getBreadcrumbs } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { getClientDebugContext } from "@/lib/client-context";
import { trackFeature } from "@/lib/analytics/tracker";
import { aktuellerZoom } from "@/lib/darstellung";

export type FeedbackContext = {
  /** Menschenlesbare Zeilen der aktiven Filter (aus describeFilters). */
  filters: string[];
  /** Aktuelle, teilbare URL inkl. Filter-Query. */
  shareUrl: string;
  counts: { shown: number; total: number; sitzungen?: number };
};

interface Props {
  open: boolean;
  onClose: () => void;
  /** Snapshot des Filter-/Ansicht-Kontexts (wird beim Absenden abgerufen). */
  getContext: () => FeedbackContext;
  /** Token aus `?feedback-mail=`; `""` = aus einer Mail ohne Token, `null` =
   *  normales Feedback. */
  mailToken?: string | null;
}

type MailVorschau = { betreff: string | null; gesendet: string | null; art: string | null };

function datumDe(iso: string | null): string {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("de-DE", {
    timeZone: "Europe/Berlin",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(d);
}

type Phase = "form" | "capturing" | "annotating" | "sending" | "done" | "error";

export default function FeedbackModal({ open, onClose, getContext, mailToken = null }: Props) {
  const ausMail = mailToken !== null;
  // undefined = lädt noch, null = kein Bezug anzeigbar.
  const [vorschau, setVorschau] = useState<MailVorschau | null | undefined>(undefined);
  const [message, setMessage] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [screenshot, setScreenshot] = useState<string | null>(null);
  const [phase, setPhase] = useState<Phase>("form");
  const [errorMsg, setErrorMsg] = useState("");
  const captureBusyRef = useRef(false);
  // Merkt sich, ob ein Klick auf dem Backdrop (nicht im Modal) BEGONNEN hat.
  // Ohne das würde eine Textmarkierung, die im Feld startet und außerhalb endet,
  // als „Klick daneben" gewertet und das Modal schließen.
  const downOnBackdrop = useRef(false);

  // Beim Öffnen zurücksetzen.
  useEffect(() => {
    if (open) {
      setPhase("form");
      setErrorMsg("");
      addBreadcrumb("action", "feedback-open", { ausMail });
    }
  }, [open, ausMail]);

  // Mail-Modus: Betreff und Datum der Mail holen, damit der Dialog sagt, um
  // welche Mail es geht. Scheitert das, fehlt nur die Anzeige; der Server
  // hängt den Bezug beim Absenden selbst an.
  useEffect(() => {
    if (!open || mailToken === null) return;
    if (!mailToken) {
      setVorschau(null);
      trackFeature("mail_feedback", { schritt: "geoeffnet", abo_art: "unbekannt" });
      return;
    }
    let aktiv = true;
    setVorschau(undefined);
    fetch(`/api/mail-feedback?t=${encodeURIComponent(mailToken)}`)
      .then(async (res) => {
        // 400 = Token kaputt oder abgeschnitten (Mailprogramm): kein Fehler
        // der App, der Dialog zeigt dann nur keinen Bezug.
        if (res.status === 400) return null;
        const data = (await res.json().catch(() => ({}))) as Partial<MailVorschau> & { ok?: boolean };
        if (!res.ok || !data.ok) throw new Error(`mail-feedback ${res.status}`);
        return { betreff: data.betreff ?? null, gesendet: data.gesendet ?? null, art: data.art ?? null };
      })
      .then((v) => {
        if (!aktiv) return;
        setVorschau(v);
        trackFeature("mail_feedback", { schritt: "geoeffnet", abo_art: v?.art ?? "unbekannt" });
      })
      .catch((err) => {
        if (!aktiv) return;
        reportError(err, { action: "mail-feedback-vorschau" });
        setVorschau(null);
        trackFeature("mail_feedback", { schritt: "geoeffnet", abo_art: "unbekannt" });
      });
    return () => {
      aktiv = false;
    };
  }, [open, mailToken]);

  // Scroll-Lock nur, solange das Formular-Overlay sichtbar ist (NICHT während
  // "capturing" — da muss die Seite bedienbar sein). AnnotationCanvas sperrt selbst.
  const formVisible = open && (phase === "form" || phase === "sending" || phase === "done" || phase === "error");
  useEffect(() => {
    if (!formVisible) return;
    const scrollY = window.scrollY;
    document.documentElement.style.overflow = "hidden";
    document.body.style.overflow = "hidden";
    document.body.style.position = "fixed";
    // Layout-Pixel, nicht Fensterpixel: sonst springt der Inhalt um den
    // Seiten-Zoom (Textgröße) versetzt, s. Popover.tsx.
    document.body.style.top = `-${scrollY / aktuellerZoom()}px`;
    document.body.style.width = "100%";
    return () => {
      document.documentElement.style.overflow = "";
      document.body.style.overflow = "";
      document.body.style.position = "";
      document.body.style.top = "";
      document.body.style.width = "";
      window.scrollTo(0, scrollY);
    };
  }, [formVisible]);

  // Escape schließt das Formular (nicht während capturing/annotating).
  useEffect(() => {
    if (!formVisible) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [formVisible, onClose]);

  if (!open) return null;

  async function doCapture() {
    if (captureBusyRef.current) return;
    captureBusyRef.current = true;
    try {
      addBreadcrumb("action", "feedback-capture");
      const { dataUrl } = await captureViewport();
      setScreenshot(dataUrl);
      setPhase("annotating");
    } catch (err) {
      reportError(err, { action: "feedback-capture" });
      setErrorMsg(
        "Das Bildschirmfoto konnte nicht aufgenommen werden. Falls gerade ein PDF geöffnet ist, schließe es und versuche es erneut."
      );
      setPhase("form");
    } finally {
      captureBusyRef.current = false;
    }
  }

  async function submit() {
    const trimmed = message.trim();
    if (!trimmed) {
      setErrorMsg("Bitte beschreibe kurz dein Feedback.");
      return;
    }
    setPhase("sending");
    setErrorMsg("");
    addBreadcrumb("action", "feedback-submit", { hasScreenshot: !!screenshot });

    let ctx: FeedbackContext = { filters: [], shareUrl: "", counts: { shown: 0, total: 0 } };
    try {
      ctx = getContext();
    } catch (err) {
      // Kontext-Snapshot ist optional (Feedback wird trotzdem gesendet), aber
      // ein Fehler hier ist ein echter Bug (z.B. in describeFilters) → melden.
      reportError(err, { action: "feedback-context" });
    }

    const payload = {
      message: trimmed,
      name: ausMail ? undefined : name.trim() || undefined,
      email: ausMail ? undefined : email.trim() || undefined,
      screenshot: ausMail ? undefined : screenshot || undefined,
      // Auch leer: das Feedback kam aus einer Mail, der Server vermerkt es.
      mailToken: mailToken ?? undefined,
      url: window.location.href,
      shareUrl: ctx.shareUrl || window.location.href,
      timestamp: new Date().toISOString(),
      referrer: document.referrer || undefined,
      filters: ctx.filters,
      counts: ctx.counts,
      breadcrumbs: getBreadcrumbs(),
      // Browser-/Umgebungs-Kontext aus dem gemeinsamen Helfer (userAgent,
      // viewport, screen, locale, timezone, connection, environment, build).
      ...getClientDebugContext(),
    };

    try {
      const res = await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean };
      if (!res.ok || !data.ok) throw new Error(`feedback failed: ${res.status}`);
      trackFeature("feedback_sent");
      if (ausMail) {
        trackFeature("mail_feedback", { schritt: "gesendet", abo_art: vorschau?.art ?? "unbekannt" });
      }
      setPhase("done");
    } catch (err) {
      reportError(err, { action: "feedback-submit" });
      setErrorMsg(
        "Das Feedback konnte nicht gesendet werden. Bitte versuche es später erneut oder schreib direkt eine E-Mail."
      );
      setPhase("error");
    }
  }

  // --- Aufnahme-Modus: Modal ausgeblendet, schwebende Leiste, Seite bedienbar ---
  if (phase === "capturing") {
    return (
      <div className="fb-capturebar" {...{ [SCREENSHOT_IGNORE_ATTR]: "" }}>
        <span className="fb-capturebar-tx">
          Scrolle/filtere zur gewünschten Stelle, dann Bildschirmfoto aufnehmen.
        </span>
        <button type="button" className="annot-btn" onClick={() => setPhase("form")}>
          Abbrechen
        </button>
        <button type="button" className="annot-btn is-primary" onClick={doCapture}>
          Bildschirmfoto aufnehmen
        </button>
      </div>
    );
  }

  // --- Annotations-Editor ---
  if (phase === "annotating" && screenshot) {
    return (
      <AnnotationCanvas
        dataUrl={screenshot}
        onCancel={() => setPhase("form")}
        onSave={(annotated) => {
          setScreenshot(annotated);
          addBreadcrumb("action", "feedback-annotated");
          setPhase("form");
        }}
      />
    );
  }

  const sending = phase === "sending";

  return (
    <div
      className="fb-backdrop"
      onMouseDown={(e) => {
        downOnBackdrop.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        // Nur schließen, wenn mousedown UND mouseup direkt auf dem Backdrop lagen
        // (echter Klick daneben), nicht bei einer aus dem Feld gezogenen Markierung.
        if (!sending && e.target === e.currentTarget && downOnBackdrop.current) onClose();
      }}
    >
      <div
        className="fb-modal"
        role="dialog"
        aria-modal="true"
        aria-label={ausMail ? "Feedback zu dieser Mail" : "Feedback geben"}
        onClick={(e) => e.stopPropagation()}
      >
        <button
          className="popover-close"
          aria-label="Schließen"
          title="Schließen"
          onClick={onClose}
          disabled={sending}
        >
          <X className="ic" aria-hidden="true" />
        </button>

        {phase === "done" ? (
          <div className="fb-done">
            <div className="fb-done-ic" aria-hidden="true">
              <Check className="ic" />
            </div>
            <h3>Danke für dein Feedback!</h3>
            <p>Es ist bei uns angekommen. Du kannst das Fenster jetzt schließen.</p>
            <button type="button" className="annot-btn is-primary" onClick={onClose}>
              Schließen
            </button>
          </div>
        ) : (
          <>
            {ausMail ? (
              <div className="fb-head">
                <h3>Feedback zu dieser Mail</h3>
                {vorschau !== null && (
                  <div className="fb-bezug" aria-busy={vorschau === undefined}>
                    <Mail className="ic" aria-hidden="true" />
                    <div className="fb-bezug-tx">
                      {vorschau === undefined ? (
                        <span className="fb-bezug-datum">Mail wird geladen…</span>
                      ) : (
                        <>
                          <strong>{vorschau.betreff ?? "Abo-Mail"}</strong>
                          {datumDe(vorschau.gesendet) && (
                            <span className="fb-bezug-datum">vom {datumDe(vorschau.gesendet)}</span>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                )}
                <p>Was passt an der Mail nicht?</p>
              </div>
            ) : (
              <div className="fb-head">
                <h3>Feedback geben</h3>
                <p>Was ist dir aufgefallen? Ein Fehler, eine fehlende Funktion, ein Wunsch?</p>
              </div>
            )}

            <label className="fb-label" htmlFor="fb-message">Dein Feedback</label>
            <textarea
              id="fb-message"
              className="fb-textarea"
              rows={5}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Beschreibe möglichst konkret, was du meinst…"
              autoFocus
              disabled={sending}
            />

            {!ausMail && (
            <div className="fb-row">
              <div className="fb-field">
                <label className="fb-label" htmlFor="fb-name">Name (optional)</label>
                <input
                  id="fb-name"
                  className="fb-input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Dein Name"
                  disabled={sending}
                />
              </div>
              <div className="fb-field">
                <label className="fb-label" htmlFor="fb-email">E-Mail (optional, für Rückfragen)</label>
                <input
                  id="fb-email"
                  className="fb-input"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="du@beispiel.de"
                  disabled={sending}
                />
              </div>
            </div>

            )}

            {!ausMail && (
            <div className="fb-shot">
              {screenshot ? (
                <div className="fb-shot-has">
                  <img className="fb-shot-thumb" src={screenshot} alt="Bildschirmfoto-Vorschau" />
                  <div className="fb-shot-actions">
                    <span className="fb-shot-ok">Bildschirmfoto angehängt</span>
                    <button type="button" className="fb-linkbtn" onClick={() => setPhase("capturing")} disabled={sending}>
                      Neu aufnehmen
                    </button>
                    <button type="button" className="fb-linkbtn" onClick={() => setScreenshot(null)} disabled={sending}>
                      Entfernen
                    </button>
                  </div>
                </div>
              ) : (
                <button type="button" className="fb-shot-add" onClick={() => setPhase("capturing")} disabled={sending}>
                  <Camera className="ic" aria-hidden="true" /> Bildschirmfoto hinzufügen (optional)
                </button>
              )}
            </div>
            )}

            {errorMsg && <div className="fb-error" role="alert">{errorMsg}</div>}

            <div className="fb-foot">
              <button type="button" className="annot-btn" onClick={onClose} disabled={sending}>
                Abbrechen
              </button>
              <button type="button" className="annot-btn is-primary" onClick={submit} disabled={sending}>
                {sending ? "Sende…" : "Feedback absenden"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
