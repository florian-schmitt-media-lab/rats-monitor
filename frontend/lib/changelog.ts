// „Was ist neu?"-Changelog: von Hand gepflegte Einträge + reine, testbare
// Logik für den Ungelesen-Punkt. Einträge werden mit dem Deploy sichtbar —
// bewusst eine TS-Datei im Repo (versioniert, kein Infra-Aufwand), analog zu
// den anderen reinen lib/-Modulen. Datumswerte bleiben ISO (Sortier-/
// Vergleichs-Key); die Anzeige übersetzt formatDatum() ins Deutsche.

export type ChangelogImage = {
  /** Absoluter Pfad unter public/ (z.B. "/changelog/foo.png"). */
  src: string;
  alt: string;
  /** Bildunterschrift im Panel — erklärt den gezeigten Bedienschritt. */
  caption: string;
};

export type ChangelogEntry = {
  /** ISO-Datum (yyyy-mm-dd) des Deploys/Features — Vergleichs- und Sortier-Key. */
  date: string;
  title: string;
  items: string[];
  /** Screenshots zum Eintrag, in Anzeige-Reihenfolge nach den items. */
  images?: ChangelogImage[];
};

/** localStorage-Schlüssel: bis zu welchem Eintrags-Datum wurde gelesen. */
export const CHANGELOG_STORAGE_KEY = "ratsmonitor-changelog-seen";

/**
 * Die Einträge selbst, neuester zuerst. Nur nutzersichtbare Änderungen —
 * Beta-verstecktes (Themen-UI) und reine Backend-Arbeit gehören hier nicht rein.
 */
export const CHANGELOG: ChangelogEntry[] = [
  {
    date: "2026-10-15",
    title: "Neues Gebiet: Landkreis Aurich",
    items: [
      "**Der Landkreis Aurich ist jetzt erfasst:** der Kreistag, die Städte Aurich, Norden und Norderney sowie die Gemeinde Dornum. Du findest sie im neuen Gebiet Landkreis Aurich.",
      "**Die letzten zwölf Monate sind rückwirkend erfasst**, mit Vorlagen, Sitzungen, Protokollen, Volltextsuche und den Mandatsträgern. Kurzzusammenfassungen gibt es für Vorlagen ab Mitte Juli 2026.",
    ],
  },
  {
    date: "2026-10-01",
    title: "Neues Gebiet: Kreis Steinburg",
    items: [
      "**Das Amt Itzehoe-Land ist jetzt erfasst.** Du findest es im neuen Gebiet Kreis Steinburg.",
      "**Das Amt ist nach Gemeinden aufgeschlüsselt.** Wer etwa nur Hohenaspe oder Kleve im Blick hat, wählt im Explorer genau diese Gemeinde.",
      "**Die letzten zwölf Monate sind rückwirkend erfasst**, mit Vorlagen, Beratungsfolge, Sitzungen, Protokollen, Volltextsuche und den Mandatsträgern. Kurzzusammenfassungen gibt es für die Vorlagen der letzten drei Monate und ab jetzt für jede neue.",
    ],
  },
  {
    date: "2026-09-25",
    title: "Neues Gebiet: Kreis Pinneberg",
    items: [
      "**Uetersen ist jetzt erfasst** und steht im neuen Gebiet Kreis Pinneberg unter „Städte“.",
      "**Die letzten zwölf Monate sind rückwirkend erfasst**, mit Vorlagen, Beratungsfolge, Sitzungen, Protokollen, Volltextsuche und den Mandatsträgern. Kurzzusammenfassungen gibt es für die Vorlagen der letzten drei Monate und ab jetzt für jede neue.",
      "**Gut zu wissen:** Uetersen trennt Beschluss- und Mitteilungsvorlagen nicht, dort heißt jede Vorlage schlicht „Vorlage“.",
    ],
  },
  {
    date: "2026-09-25",
    title: "Personendossier mit Reitern",
    items: [
      "**Reiter statt Klappabschnitte:** Aktuelle und frühere Gremien, Volltext-Fundstellen, Vorlagen und Quellen stehen im Dossier jetzt als Reiter nebeneinander.",
      "**Die Reiterleiste bleibt beim Scrollen oben stehen.** Aus einer langen Gremienliste heraus wechselt man mit einem Klick, und der neue Reiter beginnt an seinem Anfang.",
    ],
  },
  {
    date: "2026-09-25",
    title: "Übersichtlichere Vorlagenarten im Explorer",
    items: [
      "**Weniger, dafür eindeutige Vorlagenarten.** Jede Kommune benennt ihre Vorlagen anders. Was inhaltlich dasselbe ist, steht jetzt unter einer Art: Berichte, Berichtsvorlagen und der Bericht des Bürgermeisters etwa laufen mit den Mitteilungsvorlagen unter „Mitteilung / Bericht“, Papenburgs Sitzungsvorlagen und die Tischvorlagen unter „Beschlussvorlage“.",
      "**„Vorlage (allgemein)“** sammelt die Vorlagen der Kommunen, deren Ratsinformationssystem Beschlüsse und Berichte gar nicht trennt, etwa Wangerland, Uetersen oder das Amt Itzehoe-Land. Fährst du mit der Maus über die Art, steht das auch dort.",
      "**Der Originalname bleibt sichtbar:** Auf jeder Karte steht weiter die Bezeichnung aus dem Ratsinformationssystem.",
    ],
  },
  {
    date: "2026-09-23",
    title: "Neues Gebiet: Emsland",
    items: [
      "**Emsland ist jetzt erfasst** mit der Stadt Papenburg. Umschalten kannst du unter „Mein Gebiet“.",
      "**Die letzten zwölf Monate sind rückwirkend erfasst**, mit Vorlagen, Beratungsfolge, Sitzungen, Protokollen, Volltextsuche und den Mandatsträgern. Kurzzusammenfassungen gibt es für die Vorlagen der letzten drei Monate und ab jetzt für jede neue. Stündlich wird auf neue Dokumente geprüft.",
      "**Gut zu wissen:** Papenburg veröffentlicht keine Einladungen und Niederschriften im Ratsinformationssystem, dort stehen nur Vorlagen und einzelne Protokollauszüge.",
    ],
  },
  {
    date: "2026-09-23",
    title: "Größere Schrift: das neue Menü „Ansicht“",
    items: [
      "**Der Ratsmonitor lässt sich jetzt größer stellen.** Oben rechts in der Kopfleiste öffnet der Knopf „Ansicht“ ein kleines Menü mit vier Textgrößen: Klein, Mittel, Groß und Sehr groß. Schrift, Knöpfe und Abstände wachsen gemeinsam, es wird nichts abgeschnitten. Die Dokumente im PDF-Viewer bleiben in Originalgröße.",
      "**Deine Wahl wird in deinem Konto gespeichert** und gilt auf jedem Rechner, an dem du dich anmeldest. Das gilt jetzt auch für das Farbschema (Auto, Hell, Dunkel), das ebenfalls in dieses Menü umgezogen ist.",
    ],
  },
  {
    date: "2026-09-23",
    title: "Neues Gebiet: Friesland und Wilhelmshaven",
    items: [
      "**Neu ist das Gebiet Friesland/Wilhelmshaven** mit der Stadt Wilhelmshaven sowie den Gemeinden Sande und Wangerland. Umschalten kannst du unter „Mein Gebiet“.",
      "**Die letzten zwölf Monate sind rückwirkend erfasst**, mit Vorlagen, Beratungsfolge, Sitzungen, Protokollen, Volltextsuche und den Mandatsträgern. Kurzzusammenfassungen gibt es für die Vorlagen der letzten drei Monate und ab jetzt für jede neue. Stündlich wird auf neue Dokumente geprüft.",
    ],
  },
  {
    date: "2026-08-28",
    title:
      "Spätsommer-Update: Sylt, eigene Sitzungsseiten, Beschlüsse auf einen Blick",
    items: [
      "**Neu ist das Gebiet Nordfriesland** mit der Gemeinde Sylt und dem Amt Landschaft Sylt. Die letzten zwölf Monate sind rückwirkend erfasst, ab sofort wird stündlich auf neue Dokumente geprüft.",
      "**Jede Sitzung hat jetzt eine eigene Seite.** Mit Tagesordnung, Uhrzeit und Sitzungsort, allen Dokumenten und den Mitgliedern des Gremiums in der Seitenspalte, samt Foto, Fraktion und Partei. Jeder Tagesordnungspunkt führt direkt auf die zugehörige Vorlage, und die Kurzzusammenfassungen stehen dort offen.",
      "**Neu im Explorer: filtern nach dem Beratungsergebnis.** Angenommen, abgelehnt, empfohlen, vertagt, zur Kenntnis genommen, verwiesen, zurückgezogen, dazu noch nicht beraten und beraten mit offenem Ergebnis. Kombinierbar mit einstimmig oder mehrheitlich. Das Ergebnis stammt aus dem Sitzungsprotokoll, auf der Vorlagenseite steht der wörtliche Satz dazu, auf den es sich stützt.",
      "**Die Kurzzusammenfassung erzählt nach der Sitzung das Ergebnis.** Aus „Der Rat soll beschließen“ wird „Der Rat hat einstimmig beschlossen“, sobald das Protokoll veröffentlicht ist. Das passiert von allein, ohne dass du etwas neu erstellen musst.",
      "**Protokollauszüge werden erfasst.** Viele Räte veröffentlichen den Auszug zu einem einzelnen Tagesordnungspunkt Wochen vor der vollständigen Niederschrift. Diese Auszüge sind jetzt eine eigene Dokumentart mit eigener Pille im Explorer, und bei mehreren Kommunen sind sie die einzige Protokollquelle überhaupt.",
      "**Die Beratungsfolge nennt jetzt fast überall den Termin.** Bei 93 Prozent der Stationen steht das Sitzungsdatum, vorher waren es 73 Prozent. Damit ist auf einen Blick zu sehen, wann eine Vorlage als nächstes im Ausschuss oder im Rat steht.",
      "**Personen beobachten.** Im Dossier einer Person gibt es den Knopf „Person beobachten“. Danach meldet sich der Ratsmonitor, sobald die Person in einer neuen Vorlage oder in einem Protokoll auftaucht. Auf der Startseite stehen die beobachteten Personen mit Foto und Fraktion.",
      "**Themen teilen, übernehmen und nachschärfen.** Themen lassen sich der Redaktion zur Verfügung stellen und von Kolleginnen und Kollegen übernehmen, im Reiter „Themen der Redaktion“. Ein bestehendes Thema kannst du jetzt nachträglich in eigenen Worten ändern, statt es zu löschen und neu anzulegen. Was du schon per Mail bekommen hast, kommt dabei kein zweites Mal.",
      "**Ämter bei den Mandatsträgern.** Bürgermeisterin, Ratsvorsitz, Fraktionsvorsitz und Stellvertretungen stehen jetzt oben im Dossier und in der Liste, statt in der Gremien-Tabelle unterzugehen. Die Liste zeigt außerdem nur noch amtierende Mandatsträger, Ehemalige lassen sich über eine Pille einblenden. Bei Ämtern in Schleswig-Holstein steht die Mitgliedsgemeinde dabei, nicht nur der Amtsname.",
      "**Mein Gebiet sagt, was dahintersteckt.** Jede Kachel nennt jetzt, seit wann die Kommune erfasst ist und wie viele Vorlagen und Sitzungsdokumente dahinterliegen.",
    ],
  },
  {
    date: "2026-08-11",
    title: "Sommer-Update: neues Aussehen, neuer Einstieg, eigenes Gebiet",
    items: [
      "**Ein neues Gesicht.** Der Ratsmonitor ist in vier Bereiche gegliedert, die alle über dieselbe Kopfleiste erreichbar sind: Heute, Explorer, Meine Themen und Mandatsträger. Das Aussehen ist neu gestaltet.",
      "**Heute ist der neue Einstieg.** Statt direkt in den Explorer zu fallen, landest du auf einer Übersicht: was seit deinem letzten Besuch dazugekommen ist, was davon zu deinen Themen gehört und welche Sitzungen anstehen. Kurzzusammenfassungen stehen dort ebenso wie im Explorer, samt Knopf „Neu erstellen“.",
      "**Mandatsträger.** Ein eigener Bereich mit Personensuche über alle Kommunen und Dossiers zu Foto, Kontakt und Gremien. In der Liste steht jetzt zu jeder Person ein kleines Foto.",
      "**Meine Themen.** Ein Thema in einem Satz beschreiben, den Rest macht der Ratsmonitor: er sucht regelmäßig danach und meldet sich per Mail, wenn etwas Neues erscheint.",
      "**Neuer PDF-Viewer.** Dokumente öffnen schneller, haben eine eigene Suchleiste mit Trefferzählung und lassen sich mit sprechendem Dateinamen herunterladen. Gescannte Protokolle zeigen ihre erkannte Textfassung.",
      "**Mein Gebiet.** Neu ist eine eigene Seite dafür: Kommunen nach Regionen gruppiert, Schnellauswahl für ganze Landstriche, Samtgemeinden bis auf die Mitgliedsgemeinde wählbar, und rechts steht, was die Auswahl bewirkt. Das Gebiet gilt jetzt überall: auf dem Einstieg, im Explorer samt Volltextsuche, in der Mandatsträger-Liste und im Sitzungskalender. In der Filterspalte des Explorers lassen sich einzelne Kommunen für die laufende Suche abwählen, ohne die gespeicherte Auswahl zu ändern.",
      "**Zugang nur noch mit Redaktionskonto.** Der Ratsmonitor ist ein Werkzeug für die Lokalpolitik-Redaktion und deshalb komplett anmeldepflichtig.",
    ],
  },
  {
    date: "2026-07-10",
    title: "Neue Kommunen im Landkreis Osnabrück",
    items: [
      "Neu dabei: Landkreis Osnabrück (Kreistag), Bramsche, Belm, Bohmte, Bad Essen, Bad Laer, Bad Rothenfelde, Glandorf und Hilter a.T.W.",
      "Dazu die Samtgemeinde Fürstenau mit der Stadt Fürstenau sowie den Gemeinden Berge und Bippen, und die Samtgemeinde Neuenkirchen mit den Gemeinden Merzen, Neuenkirchen und Voltlage. Im Stadt-Filter lassen sich die Samtgemeinden auf ihre Mitgliedsgemeinden herunterbrechen.",
      "Für alle neuen Kommunen sind die letzten 12 Monate rückwirkend erfasst. Ab sofort wird stündlich auf neue Dokumente geprüft.",
      "Auch die Mandatsträger-Profile decken alle Kommunen ab.",
    ],
  },
  {
    date: "2026-07-10",
    title: "Mandatsträger-Bereich für alle freigeschaltet",
    items: [
      "Oben links im Explorer gibt es jetzt den Einstieg „Mandatsträger“: eine Personensuche über alle Kommunen mit Dossiers zu Foto, Kontakt und Gremien.",
      "Der zweite Weg dorthin: in einer Vorlage ein Gremium der Beratungsfolge anklicken. Im Gremium-Profil führt jeder Name direkt zum Personendossier.",
      "Telefonnummern lassen sich anklicken und wählen direkt in der Telefon-App. Die Lupe daneben zeigt die Nummer groß an, gut zum Abtippen.",
      "E-Mail-Adressen öffnen per Klick das Mailprogramm oder wandern per Kopier-Symbol in die Zwischenablage. Ein Klick auf das Foto zeigt es in Originalgröße.",
      "Frühere Gremien-Mitgliedschaften sind mit Zeitraum ausgewiesen, auch über Kommunengrenzen hinweg.",
    ],
  },
  {
    date: "2026-07-09",
    title: "Mandatsträger jetzt mit eigenen Profilen",
    items: [
      "In den Gremien-Profilen sind die Namen der Mandatsträger jetzt anklickbar.",
      "Ein Klick öffnet das Personendossier: mit Foto, Kontaktdaten und allen Gremien-Mitgliedschaften der Person, auch über Kommunengrenzen hinweg.",
      "Die Angaben kommen direkt aus den Ratsinformationssystemen und werden wöchentlich aktualisiert.",
    ],
  },
];

/**
 * Validiert einen (evtl. aus localStorage gelesenen) Wert zu einem ISO-Datum.
 * Alles andere zählt als „nie gesehen" (null) → der Punkt erscheint wieder,
 * statt durch einen kaputten Storage-Wert dauerhaft auszubleiben.
 */
export function parseSeenDate(value: unknown): string | null {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null;
}

/**
 * Gibt es Einträge, die jünger sind als der zuletzt gesehene Stand?
 * lastSeen = null bedeutet Erstbesuch → alles gilt als ungelesen (sofern es
 * überhaupt Einträge gibt). ISO-Strings vergleichen lexikografisch korrekt.
 */
export function hasUnread(entries: ChangelogEntry[], lastSeen: string | null): boolean {
  const latest = latestChangelogDate(entries);
  if (latest === null) return false;
  return lastSeen === null || latest > lastSeen;
}

/** Liefert das jüngste Eintrags-Datum (ISO) oder null bei leerem Changelog. */
export function latestChangelogDate(entries: ChangelogEntry[]): string | null {
  let latest: string | null = null;
  for (const e of entries) {
    if (latest === null || e.date > latest) latest = e.date;
  }
  return latest;
}

/** Liest den zuletzt gesehenen Stand aus localStorage (SSR-sicher). */
export function readSeenChangelogDate(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return parseSeenDate(window.localStorage.getItem(CHANGELOG_STORAGE_KEY));
  } catch {
    // localStorage kann in Privat-Modi werfen -> zählt als „nie gesehen".
    return null;
  }
}

/** Merkt sich den jüngsten Eintrag als gelesen (beim Öffnen des Panels). */
export function markChangelogSeen(entries: ChangelogEntry[]): void {
  const latest = latestChangelogDate(entries);
  if (latest === null) return;
  try {
    window.localStorage.setItem(CHANGELOG_STORAGE_KEY, latest);
  } catch {
    // Persistenz best-effort; der Punkt erscheint dann beim nächsten Besuch erneut.
  }
}
