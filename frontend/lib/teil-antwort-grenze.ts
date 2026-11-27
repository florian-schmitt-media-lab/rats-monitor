// Groessengrenze der vorgerenderten Explorer-Teile (rein, s. teil-antwort.ts).

// Vercel weist eine ISR-vorgerenderte Antwort ab 19,07 MiB ab
// (`FALLBACK_BODY_TOO_LARGE`) — die Meldung sagt „MB", gemeint sind MiB,
// also 20.000.000 Byte.
export const VERCEL_GRENZE_BYTES = 20_000_000;

// Ab hier meldet sich die Wache: ~63 % der Grenze, genug Vorlauf fuer eine
// Kommunen-Welle oder zwei, bevor ein Deploy scheitert.
export const TEIL_WARNGRENZE_BYTES = 12 * 1024 * 1024;

export function groessenBefund(bytes: number): {
  bytes: number;
  anteilVonGrenze: number;
  zuGross: boolean;
} {
  return {
    bytes,
    anteilVonGrenze: bytes / VERCEL_GRENZE_BYTES,
    zuGross: bytes >= TEIL_WARNGRENZE_BYTES,
  };
}
