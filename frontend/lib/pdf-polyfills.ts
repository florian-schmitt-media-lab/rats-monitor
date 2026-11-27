// Side-Effect-Modul: installiert die von pdfjs-dist >= 6 benoetigten Polyfills
// im aktuellen JS-Kontext. MUSS in BEIDEN Kontexten laufen, in denen pdf.js
// Code ausfuehrt: im Main-Thread (siehe PdfViewer.tsx) UND im pdf.js-Worker
// (siehe pdf-worker.ts) — iOS < 26 Safari fehlt `getOrInsertComputed` sonst in
// beiden Kontexten unabhaengig voneinander.
import { installGetOrInsertComputed } from "./map-getorinsert-polyfill";
import { installReadableStreamAsyncIterator } from "./readablestream-asynciterator-polyfill";

installGetOrInsertComputed(Map);
installGetOrInsertComputed(WeakMap);

// iOS < ~18.4 Safari: native ReadableStreams sind dort nicht async-iterierbar,
// woran pdfjs-dist getTextContent (for await ... of) scheitert.
if (typeof ReadableStream !== "undefined") {
  installReadableStreamAsyncIterator(ReadableStream);
}
