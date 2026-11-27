"use client";
// analytics: Treffer-PDFs melden /pdf (pdf_opened), sonst Navigation

// Anzeige-Teile, die sich Übersicht, Anlege- und Bearbeiten-Bildschirm teilen:
// die Ladeanzeige mit Uhr, die Trefferkarte (ein Dokument samt Stellen des
// KI-Inhaltsauszugs, Zitaten und Links; Logik in lib/abo-treffer.ts), die
// aufgeschlüsselte Regel und die Vorschau-Spalte. Alle drei
// Seiten zeigen dieselben Treffer — in der Vorschau vor dem Abonnieren, in der
// Vorschau vor dem Speichern und im Rückblick eines laufenden Abos.
//
// Regel und Vorschau liegen hier, weil Anlegen und Bearbeiten sonst zwei
// Fassungen derselben Chips pflegen müssten. Der Wortstamm-Hinweis, die
// Portal-Namen und die Trennung „Ortsbezug" / „Ausgeschlossen" sind mühsam
// erarbeitete Anzeige-Entscheidungen; sie dürfen nicht auseinanderlaufen.

import {
  begriffLabel,
  chipGruppen,
  konfidenzLabel,
  laufHinweis,
  portalLabel,
  regelKurzfassung,
  sekundenText,
  type AboRegel,
  type AboTreffer,
  type EntwurfAntwort,
  type Laufend,
} from "@/lib/abo";
import { trefferDoktypLabel, trefferStellen, trefferTitel, zitatEtikett } from "@/lib/abo-treffer";
import { vorschauEinordnung } from "@/lib/abo-vorschau-hinweis";
import { Info, Search } from "lucide-react";
import { formatDatum } from "@/lib/format-date";
import { KI_ETIKETT } from "@/lib/meldungen";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";

// Laufende Aktion: Sekundenzähler plus ein Satz dazu, was gerade passiert.
// aria-live="polite", damit Screenreader den Fortschritt mitbekommen.
export function Ladeanzeige({ laufend, sekunden }: { laufend: Laufend; sekunden: number }) {
  if (!laufend) return null;
  return (
    <div className="abo-laeuft" role="status" aria-live="polite">
      <span className="abo-spinner" aria-hidden="true" />
      <span className="abo-laeuft-text">
        {laufHinweis(laufend.aktion, sekunden)}
        <span className="abo-laeuft-uhr">{sekundenText(sekunden)}</span>
      </span>
      <span className="abo-laeuft-sub">
        Das dauert bis zu anderthalb Minuten. Lass das Fenster offen.
      </span>
    </div>
  );
}

export function TrefferKarte({
  treffer,
  verworfen,
}: {
  treffer: AboTreffer;
  verworfen?: boolean;
}) {
  const konfidenz = konfidenzLabel(treffer.konfidenz);
  const doktyp = trefferDoktypLabel(treffer);
  const stellen = trefferStellen(treffer);
  return (
    <li className={`abo-treffer-karte${verworfen ? " is-verworfen" : ""}`}>
      <div className="abo-treffer-meta">
        {treffer.kommune && <span className="abo-treffer-kommune">{treffer.kommune}</span>}
        {treffer.datum && <span>{formatDatum(treffer.datum)}</span>}
        {doktyp && <span>{doktyp}</span>}
        {treffer.gremium && <span>{treffer.gremium}</span>}
        {konfidenz && <span>{konfidenz}</span>}
      </div>
      <p className="abo-treffer-betreff">{trefferTitel(treffer)}</p>
      {stellen.map((s, i) => (
        <div className="abo-treffer-stelle" key={i}>
          {s.top && <p className="abo-treffer-top">{s.top}</p>}
          <p className="abo-treffer-grund">
            <span className="abo-treffer-etikett">{KI_ETIKETT}</span>
            {s.zusammenfassung}
          </p>
          {s.zitat && (
            <>
              <span className="abo-treffer-etikett abo-treffer-zitat-etikett">{zitatEtikett(s)}</span>
              <blockquote className="abo-treffer-zitat">{s.zitat}</blockquote>
            </>
          )}
        </div>
      ))}
      <div className="abo-treffer-links">
        {treffer.pdf_view_url && (
          <a
            className="person-link"
            href={treffer.pdf_view_url}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => addBreadcrumb("action", "abo-pdf-oeffnen", { id: treffer.id })}
          >
            PDF öffnen
          </a>
        )}
        {treffer.detail_url && (
          <a
            className="person-link"
            href={treffer.detail_url}
            target="_blank"
            rel="noopener noreferrer"
          >
            Im Ratsinformationssystem
          </a>
        )}
      </div>
    </li>
  );
}


/**
 * Die erzeugte Regel, aufgeschlüsselt: Begriffsgruppen, Ortsbezug,
 * Ausschlüsse, Portale, Begründung.
 *
 * Ohne Titel und ohne Überschrift — die unterscheiden sich zwischen Anlegen
 * (Modellvorschlag als Text) und Bearbeiten (Eingabefeld).
 */
export function RegelAnzeige({
  regel,
  kommunenGesamt,
  portalNamen,
}: {
  regel: AboRegel;
  kommunenGesamt: number | null;
  portalNamen: Record<string, string>;
}) {
  const gruppen = chipGruppen(regel);
  return (
    <>
      <p className="abo-help">{regelKurzfassung(regel)}</p>

      {gruppen.map((g, i) => (
        <div className="abo-gruppe" key={g.schluessel}>
          <span className="abo-gruppe-op">{i === 0 ? "Enthält" : "und enthält"}</span>
          <div className="chips">
            {g.begriffe.map((b) => (
              <span className="chip abo-chip" key={b}>
                {begriffLabel(b)}
              </span>
            ))}
          </div>
        </div>
      ))}

      {/* Ohne diesen Satz liest sich „modernis…" wie ein Fehler in der
          Anzeige. Er steht EINMAL unter allen Begriffsgruppen, nicht an jedem
          Chip — s. begriffLabel in lib/abo.ts. */}
      {gruppen.length > 0 && (
        <p className="abo-help abo-stamm-hinweis">
          Gesucht wird mit Wortstämmen. Beispiel: „sanier…“ findet Sanierung,
          Sanierungskosten und saniert.
        </p>
      )}

      {regel.orte.length > 0 && (
        <div className="abo-gruppe">
          <span className="abo-gruppe-op">Ortsbezug</span>
          <div className="chips">
            {regel.orte.map((o) => (
              <span className="chip abo-chip" key={o}>
                {o}
              </span>
            ))}
          </div>
        </div>
      )}

      {regel.not.length > 0 && (
        <div className="abo-gruppe">
          <span className="abo-gruppe-op">Ausgeschlossen</span>
          <div className="chips">
            {regel.not.map((n) => (
              <span className="chip abo-chip abo-chip-not" key={n}>
                {begriffLabel(n)}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="abo-gruppe">
        <span className="abo-gruppe-op">Portale</span>
        <div className="chips">
          {regel.slugs.length === 0 ? (
            <span className="chip abo-chip">
              {kommunenGesamt === null ? "Alle Kommunen" : `Alle ${kommunenGesamt} Kommunen`}
            </span>
          ) : (
            regel.slugs.map((s) => (
              <span className="chip abo-chip" key={s}>
                {portalLabel(s, portalNamen)}
              </span>
            ))
          )}
        </div>
      </div>

      {regel.begruendung && (
        <p className="abo-begruendung">
          <b>Warum diese Regel:</b> {regel.begruendung}
        </p>
      )}
      {regel.rueckfrage && (
        <p className="abo-rueckfrage">
          <b>Rückfrage:</b> {regel.rueckfrage}
        </p>
      )}
    </>
  );
}

/**
 * Die rechte Spalte: gefundene Treffer und die knapp verworfenen.
 *
 * Die Ablehnungen stehen bewusst mit dabei. Eine leere Vorschau ist sonst
 * nicht interpretierbar: Sie sagt nicht, ob das Thema im Bestand fehlt oder
 * ob die Formulierung danebengreift.
 */
export function VorschauSpalte({
  entwurf,
  laufend,
  leerText,
}: {
  entwurf: EntwurfAntwort | null;
  laufend: Laufend;
  leerText: string;
}) {
  if (!entwurf) {
    return (
      <section className="abo-block tm-vorschau-leer">
        <h2 className="abo-h2">Vorschau</h2>
        <p className="abo-leer">
          {laufend ? "Die Treffer erscheinen hier, sobald die Prüfung durch ist." : leerText}
        </p>
      </section>
    );
  }
  const einordnung = vorschauEinordnung(entwurf);
  return (
    <>
      <section className="abo-block">
        <h2 className="abo-h2">{einordnung.ueberschrift}</h2>
        {einordnung.hinweis && (
          <div className={`tm-vorschau-hinweis is-${einordnung.hinweis.art}`} role="note">
            <Info className="tm-vorschau-hinweis-ic" aria-hidden="true" />
            <div className="tm-vorschau-hinweis-text">
              <p>{einordnung.hinweis.text}</p>
              {einordnung.explorer && (
                <p>
                  Die Volltextsuche im Explorer zeigt jedes Vorkommen, auch ungeprüft:{" "}
                  {/* Neuer Tab: die Vorschau hat bis zu anderthalb Minuten
                      gerechnet und ginge beim Seitenwechsel verloren. */}
                  <a
                    className="tm-vorschau-hinweis-link"
                    href={einordnung.explorer.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={() =>
                      addBreadcrumb("action", "abo-vorschau-explorer-suche", {
                        treffer: entwurf.vorschau.length,
                      })
                    }
                  >
                    <Search className="tm-vorschau-hinweis-ic" aria-hidden="true" />
                    Nach „{einordnung.explorer.begriff}“ suchen
                  </a>
                </p>
              )}
            </div>
          </div>
        )}
        {entwurf.vorschau.length === 0 ? (
          <p className="abo-leer">
            Kein Dokument im aktuellen Bestand passt zu dieser Regel. Das muss nichts heißen:
            Vielleicht ist das Thema noch nicht in den Unterlagen angekommen. Wenn unten
            trotzdem etwas in der engeren Wahl war, hilft dir das beim Nachschärfen.
          </p>
        ) : (
          <ul className="abo-treffer">
            {entwurf.vorschau.map((t, i) => (
              <TrefferKarte key={t.id || `v${i}`} treffer={t} />
            ))}
          </ul>
        )}
      </section>

      {entwurf.knapp_daneben.length > 0 && (
        <section className="abo-block">
          <h2 className="abo-h2">In der engeren Wahl, aber verworfen</h2>
          <p className="abo-help">
            Diese Dokumente hat die Regel gefunden, das Urteil hat sie danach verworfen. Fehlt
            hier etwas, das du haben willst? Dann schärf links nach.
          </p>
          <ul className="abo-treffer">
            {entwurf.knapp_daneben.map((t, i) => (
              <TrefferKarte key={t.id || `k${i}`} treffer={t} verworfen />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
