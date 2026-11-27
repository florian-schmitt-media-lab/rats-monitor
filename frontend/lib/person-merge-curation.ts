// Reine Logik der redaktionellen Merge-Bestätigung (Overrides-Dokument
// overrides/person-merge.json im PRIVATEN Bucket). Bewusst OHNE Server-/SDK-
// Importe, damit sie isoliert (Vitest) testbar ist. Lesen/Schreiben des
// Dokuments macht lib/person-merge-store.ts, die API-Route verdrahtet beides.

import type { PersonProfil } from "./personen";

export type OverridePair = [string, string]; // zwei personen.id "<slug>:<source_id>"

export type OverrideEntry = {
  pair: OverridePair;
  von: string; // Audit: Session-E-Mail — NIE an den Browser geben (PII)
  am: string; // Audit: ISO-Timestamp — NIE an den Browser geben (PII)
};

export type OverridesDoc = {
  force_same: OverrideEntry[];
  force_split: OverrideEntry[];
};

// "undo" nimmt eine Vormerkung zurueck. Nur sinnvoll, solange der woechentliche
// Job sie noch nicht angewandt hat — die Route laesst es nur im pending-Zustand zu.
export type CurationAction = "merge" | "split" | "undo";

// Ungeordneter Vergleichsschluessel: ["a","b"] == ["b","a"].
function pairKey(pair: OverridePair): string {
  return [...pair].sort().join("\u0000");
}

// Fuegt Paare zu `add` hinzu (dedupe, ungeordnet) und entfernt sie aus `remove`.
function moveInto(
  add: OverrideEntry[],
  remove: OverrideEntry[],
  pairs: OverridePair[],
  von: string,
  am: string,
): { add: OverrideEntry[]; remove: OverrideEntry[] } {
  const wanted = new Set(pairs.map(pairKey));
  const have = new Set(add.map((e) => pairKey(e.pair)));
  const added = [...add];
  for (const pair of pairs) {
    const key = pairKey(pair);
    if (have.has(key)) continue;
    have.add(key);
    added.push({ pair, von, am });
  }
  return {
    add: added,
    remove: remove.filter((e) => !wanted.has(pairKey(e.pair))),
  };
}

// personen.id einer Quelle: "<slug>:<source_id>" (Format wie in person_merge.py).
function quelleId(q: { slug: string; source_id: string }): string {
  return `${q.slug}:${q.source_id}`;
}

// Paar fuer "Ja, zusammenfuehren": je die ERSTE Quelle beider Profile. Der
// woechentliche Job propagiert den Merge dann auf die restlichen Quellen.
export function pairForMerge(
  profilA: Pick<PersonProfil, "quellen">,
  profilB: Pick<PersonProfil, "quellen">,
): OverridePair {
  return [quelleId(profilA.quellen[0]), quelleId(profilB.quellen[0])];
}

// Paare fuer "Zusammenfuehrung aufheben": alle paarweisen Kombinationen der
// Quellen — force_split verhindert (auch transitiv), dass die Mitglieder je
// wieder in einer Gruppe landen. Bei >2 Quellen zerfaellt das Profil damit
// vollstaendig in Einzelquellen (Redaktion kann danach selektiv neu mergen).
export function pairsForSplit(profil: Pick<PersonProfil, "quellen">): OverridePair[] {
  const ids = profil.quellen.map(quelleId);
  const out: OverridePair[] = [];
  for (let i = 0; i < ids.length; i++) {
    for (let j = i + 1; j < ids.length; j++) out.push([ids[i], ids[j]]);
  }
  return out;
}

export type CurationStatus = {
  // canonical_ids der possible-match-Kandidaten, mit denen ein Merge vorgemerkt ist
  pendingMergeWith: string[];
  // Trennung dieses (noch) zusammengefuehrten Profils ist vorgemerkt
  pendingSplit: boolean;
};

// Vormerk-Status eines Profils aus dem Overrides-Dokument — rein aus Mengen-
// Logik, OHNE Zustand im Store: ein force_same-Paar mit genau EINER Seite im
// Profil ist "vorgemerkt" (die andere Seite lebt noch im Kandidaten-Profil);
// liegen beide Seiten im selben Profil, hat der Wochenlauf es schon angewandt.
// force_split spiegelbildlich: beide Seiten noch im Profil = Trennung steht aus.
export function curationStatus(
  profilQuellenIds: string[],
  partnerQuellenIdsByCanonicalId: Record<string, string[]>,
  doc: OverridesDoc,
): CurationStatus {
  const inProfil = new Set(profilQuellenIds);
  const pendingMergeWith: string[] = [];
  for (const [canonicalId, partnerIds] of Object.entries(partnerQuellenIdsByCanonicalId)) {
    const inPartner = new Set(partnerIds);
    const pending = doc.force_same.some((e) => {
      const [a, b] = e.pair;
      return (inProfil.has(a) && inPartner.has(b)) || (inProfil.has(b) && inPartner.has(a));
    });
    if (pending) pendingMergeWith.push(canonicalId);
  }
  const pendingSplit = doc.force_split.some(
    (e) => inProfil.has(e.pair[0]) && inProfil.has(e.pair[1]),
  );
  return { pendingMergeWith, pendingSplit };
}

// Wann laeuft der naechste woechentliche Personen-Abgleich? Der Cloud-Job ist
// auf montags 05:00 Europe/Berlin geplant (setup_personen_job.sh, Scheduler
// `0 5 * * 1`) — bei einer Schedule-Aenderung dort auch HIER nachziehen.
// Rechnet bewusst auf dem Berlin-Kalender (Intl, DST-sicher), egal in welcher
// Zeitzone der Besucher sitzt. Liefert z.B. "Montag, 13.07.2026, 5 Uhr".
export function naechsterAbgleich(now: Date): string {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Europe/Berlin",
    weekday: "short", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", hour12: false,
  }).formatToParts(now);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  const wochentag = { Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6, Sun: 7 }[get("weekday")] ?? 1;
  const stunde = Number(get("hour")) % 24; // "24" (Mitternacht) -> 0
  let tageBis = (1 - wochentag + 7) % 7;
  if (tageBis === 0 && stunde >= 5) tageBis = 7;
  // Datums-Arithmetik auf dem reinen Kalenderdatum (UTC-Mittag: DST-immun).
  const d = new Date(Date.UTC(Number(get("year")), Number(get("month")) - 1,
                              Number(get("day")) + tageBis, 12));
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  return `Montag, ${dd}.${mm}.${d.getUTCFullYear()}, 5 Uhr`;
}

export function applyCurationAction(
  doc: OverridesDoc,
  action: CurationAction,
  pairs: OverridePair[],
  von: string,
  am: string,
): OverridesDoc {
  if (action === "undo") {
    const wanted = new Set(pairs.map(pairKey));
    const ohne = (list: OverrideEntry[]) => list.filter((e) => !wanted.has(pairKey(e.pair)));
    return { force_same: ohne(doc.force_same), force_split: ohne(doc.force_split) };
  }
  if (action === "merge") {
    const { add, remove } = moveInto(doc.force_same, doc.force_split, pairs, von, am);
    return { force_same: add, force_split: remove };
  }
  const { add, remove } = moveInto(doc.force_split, doc.force_same, pairs, von, am);
  return { force_same: remove, force_split: add };
}
