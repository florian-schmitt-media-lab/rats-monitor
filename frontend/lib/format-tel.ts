// Grossanzeige von Telefonnummern in leicht abtippbaren Bloecken
// (Lupen-Popover im Personenprofil): "+4915112345678" -> "+49 151 123 456 78".
// Reiner String-Umbau, keine echte Telefonnummern-Validierung — die RIS-Angaben
// sind Freitext. Enthaelt der Wert keine Ziffern, kommt er unveraendert zurueck.

function blocks(digits: string): string[] {
  const out: string[] = [];
  for (let i = 0; i < digits.length; i += 3) out.push(digits.slice(i, i + 3));
  // Ein einzelnes Zeichen am Ende liest sich schlecht -> letzte Bloecke als 2+2.
  if (out.length >= 2 && out[out.length - 1].length === 1) {
    const last = out.pop()!;
    const prev = out.pop()!;
    out.push(prev.slice(0, 2), prev.slice(2) + last);
  }
  return out;
}

// tel:-URI fuer den Anruf-Button (RFC-3966-artig, nur Ziffern + fuehrendes "+").
// Deutsche Schreibweisen werden international normalisiert ("0…" -> "+49…"),
// damit der Link unabhaengig vom Standort/Client der Redaktion waehlbar ist.
export function telHref(raw: string): string | null {
  let trimmed = (raw ?? "").trim();
  // Klammer-Anmerkungen mit Buchstaben ("(Durchwahl 12)", "(privat)") streichen —
  // deren Ziffern gehoeren nicht zur Nummer. Reine Ziffern-Klammern wie die
  // Vorwahl "(0541)" bleiben stehen.
  trimmed = trimmed.replace(/\([^)]*[a-zäöü][^)]*\)/gi, " ").trim();
  // Enthaelt das Freitext-Feld mehrere Nummern ("0541 123 / 0170 456"), zaehlt
  // nur die erste: alles ab einem Trenner kappen, auf den eine neue 0/+-Gruppe
  // mit eigener Vorwahl folgt. "/" als innerer Trenner ("0171/1234567") bleibt,
  // weil dort nach dem Trenner keine 0/+-Gruppe beginnt.
  trimmed = trimmed.split(/\s*(?:\/|,|;|\boder\b)\s*(?=[+0]\d{2,})/i)[0].trim();
  const digits = trimmed.replace(/\D/g, "");
  if (!digits) return null;
  let intl: string | null = null;
  if (trimmed.startsWith("+")) intl = digits;
  else if (digits.startsWith("00")) intl = digits.slice(2);
  else if (digits.startsWith("0")) intl = `49${digits.slice(1)}`;
  // Ohne fuehrende 0/+ ist die Vorwahl nicht rekonstruierbar; ausserhalb
  // plausibler Laengen (E.164: max. 15 Ziffern) ist es keine Nummer -> kein Link.
  if (!intl || intl.length < 7 || intl.length > 15) return null;
  return `tel:+${intl}`;
}

export function formatTelBlocks(raw: string): string {
  const trimmed = (raw ?? "").trim();
  const plus = trimmed.startsWith("+");
  const digits = trimmed.replace(/\D/g, "");
  if (!digits) return trimmed;
  if (plus) {
    // Landesvorwahl (2 Ziffern, z.B. 49) als eigener Block, Rest in 3er-Bloecken.
    return `+${digits.slice(0, 2)} ${blocks(digits.slice(2)).join(" ")}`.trim();
  }
  return blocks(digits).join(" ");
}
