// Die EINE Datei für Bedeutungen: was heisst ein Feature-Name, was heisst ein
// Pfad-Segment, und was zählt als „gearbeitet".
//
// **Die Registry ist NICHT die Validierung.** Das ist der Unterschied zu v1, wo
// dieselben Listen als Türsteher dienten: ein Feature ohne Enum-Eintrag zählte
// gar nicht, und was einmal nicht gezählt wurde, war für immer weg. Seit v2
// nimmt die Route unbekannte Namen an (`validate.ts`), das Journal speichert
// sie roh, und `/statistik` zeigt sie als „unbekannt: X". Die Registry ist also
// Anzeige-Wahrheit plus Funnel-Definition plus Vertrag für den Test — und sie
// darf dem Code gefahrlos hinterherhinken.
//
// **`arbeit: true`** heisst: dieses Ereignis ist echte Recherchearbeit, nicht
// bloss Anwesenheit. Der Funnel-Schritt „gearbeitet" verlangt ein solches
// Ereignis UND kumuliert mindestens zehn Minuten aktive Zeit — eine Aktion
// allein könnte ein Fehlklick sein, Zeit allein ein offenes Fenster.
//
// **`detail`** listet die erlaubten Detail-Schlüssel eines Features. Die Liste
// ist Dokumentation, keine Filterung — aber sie ist die Stelle, an der beim
// Instrumentieren die Frage auffällt: ist das eine ID oder ein Freitext?
// Freitext (Suchbegriffe, Query-Werte mit Nutzereingaben) gehört NIE ins
// Journal, sondern ins Protokoll (`lib/protokoll/store.ts`). Diese Trennung ist
// der Kern der Zusage „das Zählwerk kennt keine Suchbegriffe".

export type FeatureEintrag = {
  /** Deutsche Anzeige auf `/statistik`. */
  label: string;
  /** Zählt für den Funnel-Schritt „gearbeitet". */
  arbeit: boolean;
  /** Erlaubte `detail`-Schlüssel. NIE Freitext (`q`, `begriff`, `stelle`). */
  detail?: string[];
};

export const FEATURE_REGISTRY: Record<string, FeatureEintrag> = {
  search_performed: { label: "Volltextsuche", arbeit: true, detail: ["treffer"] },
  // `filter` ist die ART des Filters als Enum (lib/analytics/explorer-meldung.ts,
  // FILTER_ARTEN), nie sein Wert; `aktion` ist "setzen"/"zuruecksetzen".
  filter_used: { label: "Filter genutzt", arbeit: true, detail: ["filter", "aktion"] },
  // Klick auf einen Suchvorschlag über der Trefferliste („Vorlage öffnen",
  // „Gremium öffnen", „Nächste Sitzung"). `ziel` ist ein Enum, `kommune` der
  // Slug (lib/analytics/explorer-meldung.ts).
  such_vorschlag: { label: "Suchvorschlag genutzt", arbeit: true, detail: ["ziel", "kommune"] },
  pdf_opened: { label: "PDF geöffnet", arbeit: true, detail: ["dokument", "weg", "kommune"] },
  person_opened: { label: "Personenprofil geöffnet", arbeit: true, detail: ["person"] },
  // `stand` ist ein Enum ("heute"/"historisch"), kein Datum: welchen Stichtag
  // jemand geprüft hat, ist Rechercheinhalt und gehört nicht ins Zählwerk.
  // Beantwortet wird nur, OB die zeitgenössische Besetzung überhaupt gebraucht
  // wird — die Frage, wegen der die Seite gebaut wurde.
  gremium_opened: { label: "Gremienprofil geöffnet", arbeit: true, detail: ["gremium", "stand"] },
  // Ein Name fuer beide Anlaesse, unterschieden im Detail statt in zwei
  // Zaehlern (Muster pdf_opened/weg): "wie oft laesst die Redaktion
  // zusammenfassen" soll man beantworten koennen, ohne zu addieren, und
  // "erstmals oder neu" auch. `anlass` ist ein Enum, kein Freitext.
  summary_regenerated: { label: "Zusammenfassung erzeugt", arbeit: true, detail: ["anlass"] },
  // Jemand hat ein PDF mitsamt eingezeichneten Suchtreffern gespeichert.
  // Die Zahl beantwortet, ob der Weg vom Treffer in die eigene Ablage
  // wirklich gegangen wird — er war eine Redaktionsbitte.
  pdf_markiert_gespeichert: { label: "PDF mit Markierungen gespeichert", arbeit: true },
  // Jemand hat den Bestand über die letzten 12 Monate hinaus aufgezogen (s.
  // lib/explorer-archiv). Die Zahl beantwortet, ob der Zeit-Split der Redaktion
  // im Weg steht oder ob das Archiv wirklich nur Recherche-Fälle betrifft.
  archiv_geladen: { label: "Archiv nachgeladen", arbeit: true },
  // Sprung aus der Sitzungshistorie im Gremien-Steckbrief des Explorers (eine
  // Redaktionsbitte: bis dahin nur über Sitzungsdokumente → Einladung →
  // „Zur Sitzung"). Beantwortet, ob der kurze Weg genommen wird. `kommune`
  // ist der Slug, `zeit` ein Enum ("vergangen"/"anstehend").
  gremium_sitzung_geoeffnet: {
    label: "Sitzung aus Gremien-Historie geöffnet",
    arbeit: true,
    detail: ["kommune", "zeit"],
  },
  // Jemand hat eine Sitzung in den eigenen Google Kalender übernommen.
  // `quelle` ist ein Enum ("sitzung"/"vorlage"/"heute"/"explorer") und
  // beantwortet, welcher der Einstiege genutzt wird; `kommune` ist der Slug.
  kalender_eintrag: {
    label: "Sitzung in Google Kalender eingetragen",
    arbeit: true,
    detail: ["quelle", "kommune"],
  },
  feedback_sent: { label: "Feedback gesendet", arbeit: false },
  // Knopf „Feedback zu dieser Mail geben" in den Abo-Mails (FeedbackModal im
  // Mail-Modus). `schritt` geoeffnet/gesendet, `abo_art` thema/person/gremium
  // oder unbekannt: beantwortet, welche Mails Widerspruch auslösen.
  mail_feedback: { label: "Feedback zu einer Abo-Mail", arbeit: false, detail: ["schritt", "abo_art"] },
  person_beobachtet: { label: "Person beobachtet", arbeit: true, detail: ["person"] },
  person_entbeobachtet: { label: "Beobachtung beendet", arbeit: false, detail: ["person"] },
  abo_klick: { label: "Klick aus Alert-Mail", arbeit: false, detail: ["mail", "zielart", "abo_art"] },
  // Gremien- und Sitzungs-Abos (lib/analytics/call-sites.meldeGremienAbo).
  // `typ` gremium/sitzung, `weg` knopf/abos/alternative/explorer/vorlage
  // (die letzten beiden: Beratungsfolge der Vorlagen-Karte), `kommune` der Slug.
  gremien_abo_angelegt: { label: "Gremien-Abo angelegt", arbeit: true, detail: ["typ", "weg", "kommune"] },
  gremien_abo_beendet: { label: "Gremien-Abo beendet", arbeit: false, detail: ["typ", "weg", "kommune"] },
  // Kachel auf /abos gewechselt; `art` ist gremien/themen/personen.
  abos_art_gewechselt: { label: "Abo-Art gewechselt", arbeit: false, detail: ["art"] },
  // `weg` google: der Google-Login.
  login: { label: "Anmeldung", arbeit: false, detail: ["weg"] },
  // Zugangsanfragen (lib/zugang-ablauf.ts): ein Login mit nicht freigeschalteter
  // Adresse (`mail`: erste/erneut/schon_gemeldet/voll/fehler)
  // und die Freischaltung aus der Mail an den Betreiber (`art` domain/adresse).
  login_abgelehnt: { label: "Anmeldung abgewiesen", arbeit: false, detail: ["mail"] },
  zugang_freigeschaltet: { label: "Zugang freigeschaltet", arbeit: false, detail: ["art", "wartend", "benachrichtigt"] },
  // Barrierefreiheit: jemand hat unter „Ansicht" Textgröße oder Farbschema
  // umgestellt. `achse` ist "textgroesse"/"theme", `wert` die gewählte Stufe
  // (Enum, kein Freitext) — beantwortet, ob die großen Stufen gebraucht werden.
  ansicht_geaendert: { label: "Ansicht geändert", arbeit: false, detail: ["achse", "wert"] },
  // Die Seitenspalte auf Heute umgestellt (lib/heute-spalte). `aktion` ist
  // hoch/runter/aus/ein/rueckgaengig/standard, `kasten` die Kasten-Id, `weg`
  // menue/leerzustand/anpassen: beantwortet, welcher der zwei Einstiege trägt.
  heute_spalte_geaendert: { label: "Heute-Spalte angepasst", arbeit: false, detail: ["aktion", "kasten", "weg"] },
  // Mandatsträger-Seite (lib/analytics/mandatstraeger-meldung). `filter` ist
  // die Art (suche/kommune/fraktion/amt/gremium/status/merkmal/ansicht/alle),
  // `weg` leiste/erkannt/rat/ansicht/vorschlag; nie der gewählte Wert.
  mandatstraeger_filter: { label: "Mandatsträger gefiltert", arbeit: true, detail: ["filter", "aktion", "weg"] },
  // Kachel gewählt (`aktion` waehlen) oder die Startseite umgestellt
  // (links/rechts/aus/ein/rueckgaengig/standard); `kachel` ist die Kachel-Id.
  mandatstraeger_seite_geaendert: {
    label: "Mandatsträger-Startseite angepasst",
    arbeit: false,
    detail: ["aktion", "kachel", "weg"],
  },
  mandatstraeger_ansicht_gespeichert: { label: "Mandatsträger-Ansicht gespeichert", arbeit: true },
  mandatstraeger_ansicht_entfernt: { label: "Mandatsträger-Ansicht entfernt", arbeit: false },
  // `art` mails/telefon/csv: kopiert bzw. heruntergeladen, gemeldet nach Erfolg.
  mandatstraeger_export: { label: "Mandatsträger-Kontakte übernommen", arbeit: true, detail: ["art"] },
  // Art-Pille der Veränderungen-Kachel (neu/ausgeschieden/fraktion/vorsitz/gremium/alle).
  mandatstraeger_veraenderungen: { label: "Veränderungen gefiltert", arbeit: false, detail: ["art"] },
  // Ratsansicht geöffnet, über welchen Weg auch immer; `kommune` ist der Slug.
  ratsansicht_geoeffnet: { label: "Ratsansicht geöffnet", arbeit: true, detail: ["kommune"] },
  // Umschalter amtierend/neu gewählt; `stand` heute/kuenftig.
  ratsansicht_stand: { label: "Ratsansicht: Stand gewechselt", arbeit: false, detail: ["stand", "kommune"] },
  // Menü einer Themen-Karte; `aktion` bearbeiten/testmail/gebiet. Rückblick,
  // Teilen und Löschen schreibt der Abo-Dienst ins Protokoll.
  themen_aktion: { label: "Themen-Karte: Aktion", arbeit: false, detail: ["aktion"] },
  // Auslöser eines Personen-Abos geschaltet; `ausloeser` dokumente/stammdaten,
  // `aktion` an/aus.
  person_ausloeser_geaendert: {
    label: "Personen-Abo: Auslöser geändert",
    arbeit: false,
    detail: ["ausloeser", "aktion", "person"],
  },
  // Melder in lib/analytics/oberflaeche-meldung.ts (seit 2026-10-09, vorher nur
  // Breadcrumbs). Alle Details sind feste Wörter bzw. der Gebiets-Slug.
  // `aktion` email_kopiert/email_geoeffnet/anruf/nummer_gross: wie jemand eine
  // Person aus dem Dossier erreicht (nie die Adresse oder Nummer).
  person_kontakt: { label: "Kontakt aus dem Dossier genutzt", arbeit: true, detail: ["aktion"] },
  // Gebietswahl von Hand; `aktion` region/schnellauswahl/keine/gruppe_an/…,
  // `gebiet` der Gebiets-Slug, nie die Kommunenliste.
  gebiet_geaendert: { label: "Gebiet geändert", arbeit: false, detail: ["aktion", "gebiet", "weg"] },
  // Geteilter Link aus einem fremden Gebiet als Gastansicht (lib/link-gebiet):
  // `aktion` angezeigt/zu_meinem_gebiet, `seite` personen/explorer, `gebiet`
  // das Gebiet des Links, `quelle` parameter/abgeleitet (alter Link).
  gast_gebiet: { label: "Link aus fremdem Gebiet geöffnet", arbeit: false, detail: ["aktion", "seite", "gebiet", "quelle"] },
  // Gebietskarte (Mein Gebiet): `aktion` zoom/zoom_zurueck/ansicht/vorschau/suche,
  // `ansicht` beides/karte/liste, `ergebnis` der Suche eigen/nah/fremd/keine/geleert.
  gebiet_karte: { label: "Gebietskarte bedient", arbeit: false, detail: ["aktion", "ansicht", "ergebnis"] },
  // /themen: `filter` typ/kommune/suche (Suchfeld nach 1,5 s Ruhe, nie der
  // Begriff), `aktion` setzen/zuruecksetzen.
  themen_filter: { label: "Themen gefiltert", arbeit: true, detail: ["filter", "aktion"] },
  // Suchleiste im PDF-Viewer, je Dokument und Aktion einmal; `aktion`
  // eingabe/springen/seite/zuruecksetzen.
  pdf_suche: { label: "Im PDF gesucht", arbeit: true, detail: ["aktion"] },
  // Fundstellen-Reiter im Dossier: `segment` inhalt/anwesenheit.
  person_fundstellen_segment: {
    label: "Fundstellen: Segment gewechselt",
    arbeit: false,
    detail: ["segment"],
  },
  // Reiter im Personendossier; `reiter` die feste Reiter-Id, `weg` klick/taste.
  dossier_reiter: { label: "Dossier-Reiter gewählt", arbeit: false, detail: ["reiter", "weg"] },
  // Startseite „Heute"; `aktion` fokus/alle_gelesen/personen_meldungen/
  // gebiet_oeffnen, `fokus` neu/themen/woche/alle.
  heute_aktion: { label: "Heute: Aktion", arbeit: false, detail: ["aktion", "fokus"] },
  // Fehlende Kommune vorgeschlagen; `bescheid` true/false, nie der Text.
  kommune_gewuenscht: { label: "Kommune vorgeschlagen", arbeit: false, detail: ["bescheid", "weg"] },
  // Storyalarm (lib/analytics/storyalarm-meldung.ts). `weg` liste/mail/verweis/
  // direkt, nach einem Klick auf einen Querverweis dessen Seite (vorlage/person/
  // gremium/sitzung/heute); `kategorie` und `herkunft` aus dem Fund-Vertrag.
  storyalarm_fund_geoeffnet: {
    label: "Storyalarm: Fund geöffnet",
    arbeit: true,
    detail: ["weg", "kategorie", "herkunft"],
  },
  // `filter` kategorie/staerke/gemerkt/signal/alle, `wert` ein Katalog-Schlüssel.
  storyalarm_filter: { label: "Storyalarm gefiltert", arbeit: true, detail: ["filter", "aktion", "wert"] },
  // `urteil` trifft_zu/kein_fund/bekannt/keins, `weg` ansicht/mail; aus der Mail
  // schreibt app/api/storyalarm/rueckmeldung das Journal-Ereignis.
  storyalarm_rueckmeldung: {
    label: "Storyalarm: Einschätzung",
    arbeit: true,
    detail: ["urteil", "weg", "aktion"],
  },
  storyalarm_gemerkt: { label: "Storyalarm: Fund gemerkt", arbeit: true, detail: ["an", "ort"] },
  // `was` link/frage/alle_fragen.
  storyalarm_kopiert: { label: "Storyalarm: kopiert", arbeit: true, detail: ["was"] },
  // Meldet der Abo-Dialog (app/storyalarm/components/StoryalarmAboKnopf.tsx).
  storyalarm_abo: {
    label: "Storyalarm-Abo",
    arbeit: false,
    detail: ["aktion", "takt", "nur_stark", "gebiete_n", "mit_wunsch"],
  },
  // Wunsch aus der Hinweisleiste „Storyalarm noch nicht in deinem Gebiet“; `weg` ein_klick/formular.
  storyalarm_wunsch: { label: "Storyalarm für ein Gebiet gewünscht", arbeit: false, detail: ["weg", "gebiete_n", "mit_text"] },
  versand: {
    label: "Alert-Versand (Lauf)",
    arbeit: false,
    detail: [
      "mails", "empfaenger", "dokumente",
      "mails_thema", "mails_person",
      "empfaenger_thema", "empfaenger_person",
      "dokumente_thema", "dokumente_person",
    ],
  },
};

export const SEITEN_REGISTRY: Record<string, string> = {
  explorer: "Explorer",
  pdf: "PDF-Ansicht",
  personen: "Mandatsträger",
  person: "Personenprofil",
  themen: "Themen",
  "themen-monitoring": "Themen-Monitoring",
  abos: "Abos",
  storyalarm: "Storyalarm",
  vorlage: "Vorlagen-Detail",
  sitzung: "Sitzungs-Detail",
  gremium: "Gremien-Detail",
  gebiet: "Gebiet",
  feedback: "Feedback-Admin",
  statistik: "Statistik",
  zugang: "Zugang freischalten (Admin)",
  // Kein Pfad-Segment, sondern der Sammeltopf des Rollups für Ereignisse ohne
  // verwertbaren Pfad (`analytics_rollup.BEREICH_UNBEKANNT`). Ohne Eintrag
  // stünde auf /statistik „unbekannt: unbekannt".
  unbekannt: "Ohne Pfad",
};

/** Segmente, die bewusst keine Seite sind: technische Endpunkte und die
 *  Anmeldewege selbst. Wer sich anmeldet, hat noch nichts angesehen. */
export const SEITEN_AUSGENOMMEN = ["api", "anmelden", "login"];

/** Label eines Bereichs für die Anzeige — unbekannte Segmente werden als
 *  solche ausgewiesen, statt still zu verschwinden. */
export function seitenLabel(bereich: string): string {
  return SEITEN_REGISTRY[bereich] ?? `unbekannt: ${bereich}`;
}

/** Label eines Features für die Anzeige. */
export function featureLabel(name: string): string {
  return FEATURE_REGISTRY[name]?.label ?? `unbekannt: ${name}`;
}

/** Zählt dieses Feature als Recherchearbeit?
 *
 *  Ein unbekanntes Feature zählt bewusst NICHT als Arbeit: der Funnel würde
 *  sonst durch jedes frisch instrumentierte Ereignis wachsen, bevor jemand
 *  entschieden hat, ob es überhaupt Arbeit ist. */
export function istArbeit(name: string): boolean {
  return FEATURE_REGISTRY[name]?.arbeit === true;
}
