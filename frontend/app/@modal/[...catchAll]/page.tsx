// Schliesst das Personen-Modal, sobald der Nutzer aus ihm heraus irgendwohin
// navigiert (Gremienlink im Dossier, Treffer im Volltext, Kopfleiste).
//
// Warum es diese Datei braucht: Next haelt einen Parallel-Slot bei einer
// Client-Navigation auf seinem letzten aktiven Stand, wenn die neue Route den
// Slot nicht selbst belegt (parallel-routes.md: "client-side navigations to a
// route that no longer match the slot will remain visible"). Das Dossier blieb
// deshalb ueber der frisch geladenen Gremienseite liegen, und weil
// PersonModal per router.back() schliesst, nahm das Schliessen die ganze
// Navigationskette mit zurueck (gemeldet am 17.09.2026 mit Bildschirmvideo).
// `default.tsx` deckt diesen Fall NICHT ab -- es greift nur beim harten Laden.
//
// Die dokumentierte Loesung ist ein Catch-all im Slot, der `null` rendert. Die
// Intercepting-Route (.)person/[id] ist spezifischer und gewinnt weiterhin,
// das Dossier oeffnet also wie bisher.
export default function ModalSchliessen() {
  return null;
}
