"use client";
// analytics: die Sortierung meldet explorer-client (filter_used sortierung), sonst nur Aufklappen

import { Fragment, useEffect, useState, type ReactNode } from "react";
import { artErklaerung, artHinweis, farbKlasse } from "@/lib/vorlagenart";
import { NachladeAnker } from "@/app/components/NachladeAnker";
import { KARTEN_START, listenStand, mehrKarten } from "@/lib/karten-nachladen";
import { SORT_OPTIONEN, type SortValue } from "@/lib/sortierung";
import { startetOffen, type Gruppe, type TrefferEintrag } from "@/lib/treffer-gruppen";

// Die Trefferliste als aufklappbare Gruppen — gemeinsam genutzt von der
// Explorer-Trefferliste und von „Wo der Name im Volltext auftaucht" im
// Personen-Dossier. Die Regel, WELCHE Gruppen es gibt und wie innerhalb
// sortiert wird, liegt in lib/treffer-gruppen.ts; diese Datei rendert nur.
//
// **Zugeklappt heisst wirklich leer.** Das `<details>` ist kontrolliert
// (`open` + `onToggle`), und der Körper wird nur gerendert, wenn die Gruppe
// offen ist. Ein unkontrolliertes `<details>` hätte alle Karten im DOM und nur
// versteckt — genau das, was die Gruppierung vermeiden soll. Vorher standen im
// Explorer bis zu 400 Sitzungs-Karten ungedrosselt untereinander.
//
// **Das progressive Nachladen sitzt je Gruppe**, nicht mehr über der ganzen
// Liste: eigener Zähler, eigener Anker, eigener Überlauf-Hinweis. `KARTEN_MAX`
// gilt damit je Gruppe.
//
// **Die einzige Gruppe beginnt offen** (lib/treffer-gruppen `startetOffen`).
// Der `key` trägt das mit: wechselt die Liste zwischen „eine Gruppe" und
// „mehrere" (Filter, Umschalter im Dossier), beginnt der Block neu mit dem
// passenden Startzustand. Ein Sortierwechsel lässt Aufgeklapptes stehen.

export function SortAuswahl({
  value,
  onChange,
  erlaubt,
  sucheAktiv = true,
}: {
  value: SortValue;
  onChange: (s: SortValue) => void;
  /** Auf diese Werte beschränken (das Dossier kennt keine Dienststelle). */
  erlaubt?: readonly SortValue[];
  /** Ohne Suche trägt „Relevanz" nichts — der Rang kommt vom Such-Service. */
  sucheAktiv?: boolean;
}) {
  const optionen = SORT_OPTIONEN.filter(
    (o) => (!erlaubt || erlaubt.includes(o.value)) && (sucheAktiv || !o.nurBeiSuche)
  );
  return (
    <div className="sortwrap">
      Sortierung:
      <select
        className="fld"
        style={{ width: "auto" }}
        value={value}
        onChange={(e) => onChange(e.target.value as SortValue)}
      >
        {optionen.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

export function TrefferGruppen<T>({
  gruppen,
  renderKarte,
  karteKey,
  leerText,
  gruppenHinweis,
  onToggle,
}: {
  gruppen: Gruppe<T>[];
  renderKarte: (e: TrefferEintrag<T>) => ReactNode;
  karteKey: (e: TrefferEintrag<T>) => string;
  leerText: string;
  /** Zusatzzeile im Körper einer bestimmten Gruppe (z.B. ein Heuristik-Vorbehalt). */
  gruppenHinweis?: (g: Gruppe<T>) => ReactNode;
  onToggle?: (key: string, offen: boolean) => void;
}) {
  if (gruppen.length === 0) return <div className="empty">{leerText}</div>;
  const offen = startetOffen(gruppen.length);
  return (
    <div className="tg-liste">
      {gruppen.map((g) => (
        <TrefferGruppeBlock
          key={offen ? `${g.key}:allein` : g.key}
          gruppe={g}
          startOffen={offen}
          renderKarte={renderKarte}
          karteKey={karteKey}
          hinweis={gruppenHinweis?.(g)}
          onToggle={onToggle}
        />
      ))}
    </div>
  );
}

function TrefferGruppeBlock<T>({
  gruppe,
  startOffen,
  renderKarte,
  karteKey,
  hinweis,
  onToggle,
}: {
  gruppe: Gruppe<T>;
  startOffen: boolean;
  renderKarte: (e: TrefferEintrag<T>) => ReactNode;
  karteKey: (e: TrefferEintrag<T>) => string;
  hinweis?: ReactNode;
  onToggle?: (key: string, offen: boolean) => void;
}) {
  const [offen, setOffen] = useState(startOffen);
  const [sichtbar, setSichtbar] = useState(KARTEN_START);

  // Jede neue Trefferliste (Filter-, Such- oder Sortierwechsel) beginnt wieder
  // beim ersten Schwung — sonst stünden nach einem Filterwechsel sofort wieder
  // hunderte Karten da, obwohl man ganz oben in einer frischen Liste steht.
  useEffect(() => setSichtbar(KARTEN_START), [gruppe.eintraege]);

  const liste = listenStand(gruppe.eintraege.length, sichtbar);
  const gezeigt = offen ? gruppe.eintraege.slice(0, liste.karten) : [];

  return (
    <details
      className="tg"
      open={offen}
      onToggle={(e) => {
        const jetzt = e.currentTarget.open;
        setOffen(jetzt);
        onToggle?.(gruppe.key, jetzt);
      }}
    >
      <summary
        className="tg-kopf"
        title={gruppe.familie === "vorlage" ? artErklaerung(gruppe.label) : undefined}
      >
        <span className={`art ${farbKlasse(gruppe.label)}`}>{gruppe.label}</span>
        <span className="tg-zahl">
          <b>{gruppe.eintraege.length}</b> Treffer
        </span>
        {gruppe.familie === "vorlage" && artHinweis(gruppe.label) && (
          <span className="tg-art-hinweis">{artHinweis(gruppe.label)}</span>
        )}
        <GruppenHinweis gruppe={gruppe} />
      </summary>
      {offen && (
        <div className="tg-leib">
          {hinweis}
          <div className="cards">
            {gezeigt.map((e) => (
              <Fragment key={karteKey(e)}>{renderKarte(e)}</Fragment>
            ))}
            {liste.nachladen && (
              <NachladeAnker
                karten={liste.karten}
                onNah={() =>
                  setSichtbar((s) => {
                    const next = mehrKarten(s);
                    return next === s ? s : next;
                  })
                }
              />
            )}
            {liste.ueberlauf > 0 && (
              <div className="empty">
                … und {liste.ueberlauf} weitere. Filter verfeinern, um alle zu sehen.
              </div>
            )}
          </div>
        </div>
      )}
    </details>
  );
}

/**
 * Sagt, wenn die gewählte Sortierung in dieser Gruppe nicht greift.
 *
 * Eine Gruppe aus Sitzungsunterlagen hat unter „Vorlagennummer" keinen
 * einzigen Schlüssel und steht dann nach Datum. Das schweigend zu tun hieße,
 * eine Reihenfolge zu behaupten, die es nicht gibt.
 */
function GruppenHinweis<T>({ gruppe }: { gruppe: Gruppe<T> }) {
  const teile: string[] = [];
  const zurueck = SORT_OPTIONEN.find((o) => o.value === gruppe.sortiertNach);
  if (gruppe.sortAbweichend && zurueck) teile.push(`nach ${zurueck.label}`);
  else if (gruppe.ohneSchluessel > 0) {
    teile.push(`${gruppe.ohneSchluessel} ohne Sortierwert, am Ende`);
  }
  if (teile.length === 0) return null;
  return <span className="tg-hinweis">{teile.join(" · ")}</span>;
}
