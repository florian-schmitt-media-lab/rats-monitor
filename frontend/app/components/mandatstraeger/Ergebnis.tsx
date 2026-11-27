"use client";

// Das Ergebnis eines Filters: eine Tabelle mit Kontakt je Zeile, Auswahl und
// „E-Mails kopieren". Für die Recherche („alle CDU-Fraktionsvorsitzenden im
// Landkreis anrufen") ist das der kürzeste Weg vom Filter zum Telefon.

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { BookmarkPlus, Copy, Download, Phone } from "lucide-react";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeMandExport } from "@/lib/analytics/mandatstraeger-meldung";
import { reportError } from "@/lib/error-reporting/reporter";
import type { MandatstraegerZeile } from "@/lib/mandatstraeger";
import { AvatarZoom } from "./teile";

const SCHRITT = 200;

function csv(zeilen: MandatstraegerZeile[]): string {
  // Ein Apostroph vor =, +, - und @ hält Excel davon ab, die Zelle als Formel
  // zu lesen (Werte stammen aus fremden RIS-Seiten).
  const feld = (s: string | undefined) => {
    const v = (s ?? "").replace(/"/g, '""');
    return `"${/^[=+\-@]/.test(v) ? `'${v}` : v}"`;
  };
  const kopf = ["Name", "Amt", "Fraktion", "Kommune", "E-Mail", "Telefon"].map(feld).join(";");
  const rumpf = zeilen.map((z) =>
    [z.anzeige, z.amt?.amt, z.fraktion, z.ort, z.email, z.telefon].map(feld).join(";"),
  );
  // BOM, damit Excel die Umlaute erkennt.
  return "﻿" + [kopf, ...rumpf].join("\r\n");
}

async function kopiere(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (err) {
    // Ohne Zwischenablage-Recht (ältere Browser, Iframe) sagt die Rückmeldung
    // es; gemeldet wird trotzdem, damit ein Muster auffällt.
    reportError(err, { action: "mandatstraeger-kopieren" });
    return false;
  }
}

export default function Ergebnis({
  zeilen,
  titel,
  hrefFuer,
  beobachtet,
  onAnsichtSpeichern,
  kannSpeichern,
}: {
  zeilen: MandatstraegerZeile[];
  titel: React.ReactNode;
  hrefFuer: (id: string) => string;
  beobachtet: ReadonlySet<string>;
  onAnsichtSpeichern: () => void;
  kannSpeichern: boolean;
}) {
  // Abgewählt statt ausgewählt merken: neue Treffer (anderer Filter) sind
  // dann von selbst dabei, und „alle" ist der Ausgangszustand.
  const [abgewaehlt, setAbgewaehlt] = useState<Set<string>>(new Set());
  const [sichtbar, setSichtbar] = useState(SCHRITT);
  const [meldung, setMeldung] = useState<string | null>(null);
  useEffect(() => setSichtbar(SCHRITT), [zeilen]);
  useEffect(() => {
    if (!meldung) return;
    const t = setTimeout(() => setMeldung(null), 4000);
    return () => clearTimeout(t);
  }, [meldung]);

  const gewaehlt = useMemo(() => zeilen.filter((z) => !abgewaehlt.has(z.id)), [zeilen, abgewaehlt]);
  const mitMail = gewaehlt.filter((z) => z.email);
  const mitTelefon = gewaehlt.filter((z) => z.telefon);
  const nMail = zeilen.filter((z) => z.email).length;
  const nTelefon = zeilen.filter((z) => z.telefon).length;
  const alleAn = abgewaehlt.size === 0 || zeilen.every((z) => !abgewaehlt.has(z.id));

  async function mails() {
    addBreadcrumb("action", "mandatstraeger-mails-kopieren", { anzahl: mitMail.length });
    const ok = await kopiere(mitMail.map((z) => z.email).join("; "));
    if (ok) meldeMandExport("mails");
    const ohne = gewaehlt.length - mitMail.length;
    setMeldung(
      ok
        ? `${mitMail.length} E-Mail-Adressen kopiert.${ohne ? ` ${ohne} ohne Adresse im Ratsinformationssystem.` : ""}`
        : "Kopieren ging nicht. Der Browser hat den Zugriff auf die Zwischenablage verweigert.",
    );
  }

  async function telefone() {
    addBreadcrumb("action", "mandatstraeger-telefone-kopieren", { anzahl: mitTelefon.length });
    const ok = await kopiere(mitTelefon.map((z) => `${z.anzeige}\t${z.telefon}`).join("\n"));
    if (ok) meldeMandExport("telefon");
    setMeldung(ok ? `${mitTelefon.length} Telefonnummern kopiert.` : "Kopieren ging nicht.");
  }

  function herunterladen() {
    addBreadcrumb("action", "mandatstraeger-csv", { anzahl: gewaehlt.length });
    meldeMandExport("csv");
    const url = URL.createObjectURL(new Blob([csv(gewaehlt)], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "mandatstraeger.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="kachel mt-ergebnis" aria-label="Ergebnis">
      <div className="mt-ergebnis-kopf">
        <p className="mt-ergebnis-satz">
          {titel}
          {zeilen.length > 0 && (
            <span className="mt-muted">
              {" "}
              E-Mail bei {nMail}, Telefon bei {nTelefon}.
            </span>
          )}
        </p>
        {zeilen.length > 0 && (
          <div className="mt-aktionen">
            <button type="button" className="btn btn-primary" onClick={mails} disabled={!mitMail.length}>
              <Copy className="ic" aria-hidden="true" />
              E-Mails kopieren ({mitMail.length})
            </button>
            <button type="button" className="btn" onClick={telefone} disabled={!mitTelefon.length}>
              <Phone className="ic" aria-hidden="true" />
              Telefonliste kopieren
            </button>
            <button type="button" className="btn btn-ghost" onClick={herunterladen} disabled={!gewaehlt.length}>
              <Download className="ic" aria-hidden="true" />
              Als Tabelle (CSV)
            </button>
            {kannSpeichern && (
              <button type="button" className="btn mt-rechts" onClick={onAnsichtSpeichern}>
                <BookmarkPlus className="ic" aria-hidden="true" />
                Als Ansicht speichern
              </button>
            )}
          </div>
        )}
        {meldung && (
          <p className="abo-ok mt-meldung" role="status">
            {meldung}
          </p>
        )}
      </div>

      {zeilen.length === 0 ? (
        <div className="leerraum">
          <b>Niemand gefunden.</b>
          Unter diesen Filtern gibt es keinen Eintrag. Die Profile stammen aus den
          Ratsinformationssystemen, wer dort nicht geführt wird, fehlt hier.
        </div>
      ) : (
        <div className="mt-tabelle-rahmen">
          <table className="mt-tabelle">
            <thead>
              <tr>
                <th className="mt-wahl">
                  <input
                    type="checkbox"
                    aria-label="Alle auswählen"
                    checked={alleAn}
                    onChange={() =>
                      setAbgewaehlt(alleAn ? new Set(zeilen.map((z) => z.id)) : new Set())
                    }
                  />
                </th>
                <th>Name</th>
                <th>Fraktion und Ort</th>
                <th>E-Mail</th>
                <th>Telefon</th>
              </tr>
            </thead>
            <tbody>
              {zeilen.slice(0, sichtbar).map((z) => (
                <tr key={z.id}>
                  <td className="mt-wahl">
                    <input
                      type="checkbox"
                      aria-label={`${z.anzeige} auswählen`}
                      checked={!abgewaehlt.has(z.id)}
                      onChange={() =>
                        setAbgewaehlt((s) => {
                          const n = new Set(s);
                          if (n.has(z.id)) n.delete(z.id);
                          else n.add(z.id);
                          return n;
                        })
                      }
                    />
                  </td>
                  <td>
                    {/* Foto und Name liegen nebeneinander statt ineinander:
                        ein Klick aufs Gesicht zieht das Portrait groß auf, ein
                        Klick auf den Namen öffnet das Dossier (wie in der
                        Mitgliederliste, ein Knopf im Link wäre ungültig). */}
                    <span className="mt-name">
                      <AvatarZoom name={z.name} foto={z.foto} />
                      <Link href={hrefFuer(z.id)} scroll={false} prefetch={false} className="mt-name-link">
                        <span className="mt-name-text">
                          {z.anzeige}
                          {beobachtet.has(z.id) && <span className="visually-hidden"> (beobachtet)</span>}
                        </span>
                        {z.amt && <span className="pers-amt mt-amt">{z.amt.amt}</span>}
                        {z.status !== "amtierend" && (
                          <span className="pers-ehemalig">{z.status === "gewaehlt" ? "gewählt" : "ehemalig"}</span>
                        )}
                      </Link>
                    </span>
                  </td>
                  <td>
                    <span className="mt-zelle-haupt">{z.fraktion ?? ""}</span>
                    <span className="mt-muted">{z.ort}</span>
                  </td>
                  <td>{z.email ? <a href={`mailto:${z.email}`}>{z.email}</a> : null}</td>
                  <td className="mt-nowrap">{z.telefon ? <a href={`tel:${z.telefon.replace(/[^\d+]/g, "")}`}>{z.telefon}</a> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {zeilen.length > sichtbar && (
            <p className="pers-zaehler">
              {sichtbar} von {zeilen.length} gezeigt.{" "}
              <button type="button" className="pers-zaehler-knopf" onClick={() => setSichtbar((n) => n + SCHRITT)}>
                Weitere {Math.min(SCHRITT, zeilen.length - sichtbar)} zeigen
              </button>
            </p>
          )}
        </div>
      )}
    </section>
  );
}
