import { splitSnippet } from "@/lib/fulltext-search";

// Rendert einen FTS5-snippet()-String SICHER: Treffer sind mit den Steuerzeichen
// U+0001/U+0002 umschlossen (SQL char(1)/char(2)). Wir splitten die Sentinels in JS
// (splitSnippet) und rendern Treffer als echte <mark>-React-Elemente. Als React-
// Text-Children wird alles automatisch HTML-escaped -> der (nicht escapte) gescrapte
// PDF-Volltext kann kein Markup einschleusen (kein dangerouslySetInnerHTML = kein
// Stored-XSS).
export default function Snippet({ text }: { text: string }) {
  const segs = splitSnippet(text);
  return (
    <>
      {segs.map((s, i) =>
        s.mark ? <mark key={i}>{s.text}</mark> : <span key={i}>{s.text}</span>
      )}
    </>
  );
}
