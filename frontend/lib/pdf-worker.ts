// Worker-Shim: laedt zuerst die Polyfills, dann den echten pdf.js-Worker.
// PdfViewer.tsx setzt GlobalWorkerOptions.workerSrc auf dieses Modul statt
// direkt auf pdf.worker.min.mjs, damit `getOrInsertComputed` auch IM Worker
// existiert (der Worker ist ein eigener JS-Kontext, den der Main-Thread-Polyfill
// nicht erreicht). Import-Reihenfolge ist entscheidend: Polyfill vor Worker.
import "./pdf-polyfills";
import "pdfjs-dist/build/pdf.worker.min.mjs";
