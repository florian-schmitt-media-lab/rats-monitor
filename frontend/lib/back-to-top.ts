// Reiner Sichtbarkeits-Prädikat für den mobilen "Nach oben"-Button. Der Button
// erscheint erst, wenn man ungefähr eine Bildschirmhöhe weit gescrollt hat — so
// verdeckt er am Seitenanfang nichts, ist aber in der langen Trefferliste da.
export const BACK_TO_TOP_THRESHOLD = 600;

export function shouldShowBackToTop(
  scrollY: number,
  threshold: number = BACK_TO_TOP_THRESHOLD
): boolean {
  return scrollY >= threshold;
}
