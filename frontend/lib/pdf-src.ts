// SSRF-/Open-Proxy-Schutz fuer den PDF-Viewer: der `src`-Parameter aus der URL
// darf nur auf eine PDF im vertrauenswuerdigen GCS-Bucket zeigen. Nimmt entweder
// einen blanken Objekt-Key ("melle/vorlagen/…​.pdf") oder eine volle URL
// unter der Basis entgegen und liefert die kanonische, sichere URL zurueck oder
// `null`, wenn irgendetwas nicht passt.

const DEFAULT_BASE = "https://storage.googleapis.com/example-ratsmonitor-data";

export function resolvePdfSrc(
  raw: string | null | undefined,
  base: string = DEFAULT_BASE
): string | null {
  if (!raw) return null;

  const prefix = base.replace(/\/+$/, "") + "/";

  // Volle URL (mit Schema) -> muss unter der Basis liegen; auf den Key herunter-
  // brechen. Fremder Host / anderes Schema fliegt hier raus.
  let key = raw;
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(raw)) {
    if (!raw.startsWith(prefix)) return null;
    key = raw.slice(prefix.length);
  }
  if (!key) return null;
  // Ein gueltiger Objekt-Key beginnt nie mit "/". Fuehrende Slashes waeren
  // entweder host-absolut ("/x" -> verlaesst den Bucket-Praefix) oder protokoll-
  // relativ ("//host" -> fremder Host) -> beides ablehnen.
  if (key.startsWith("/")) return null;

  // Gegen die Basis aufloesen: der WHATWG-URL-Parser normalisiert Dot-Segmente
  // (auch prozent-kodierte wie %2e%2e) und protokoll-relative Referenzen (//host).
  // Verlaesst das Ergebnis den Bucket-Praefix, ist die Quelle unzulaessig.
  let resolved: URL;
  try {
    resolved = new URL(key, prefix);
  } catch {
    return null;
  }
  if (!resolved.href.startsWith(prefix)) return null; // ausserhalb des Buckets
  if (!/\.pdf$/i.test(resolved.pathname)) return null; // wir rendern nur PDFs

  return resolved.href;
}
