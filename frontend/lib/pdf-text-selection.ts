// Word-artiges Auswahl-Verhalten fuer den PDF-Text-Layer.
//
// Die blanke `TextLayer`-Klasse von pdfjs-dist rendert nur die (absolut
// positionierten, unsichtbaren) Text-Spans. Zieht man mit gedrueckter Maustaste
// unter die letzte Zeile eines Absatzes, erweitert der Browser die Auswahl
// geometrisch auf den naechsten Span in Dokumentreihenfolge — also Inhalt weiter
// unten auf der Seite. Ergebnis: der Rest der Seite wird mitmarkiert.
//
// pdf.js loest das in seinem `TextLayerBuilder` (im schweren `web/pdf_viewer.mjs`-
// Bundle, das wir bewusst NICHT einbinden) ueber ein `endOfContent`-Element plus
// einen globalen `selectionchange`-Listener: das Element wird bei jeder
// Auswahl-Aenderung direkt HINTER den aktuellen Auswahl-Anker geschoben und auf
// Seitengroesse aufgeblaht, sodass es die Auswahl "auffaengt", statt Inhalt
// darunter mitzunehmen.
//
// Dieses Modul ist ein treuer, schlanker Port genau dieser Logik (ohne das
// Bundle): ein gemeinsamer globaler Listener + `registerTextLayer(div)` je Seite.
// Zusaetzlich: Zeilenend-Snapping beim Ziehen (s. snapTargetAt) und ein
// Copy-Reflow, der weiche Zeilenumbrueche beim Kopieren zu Leerzeichen macht
// (s. tagSoftLineBreaks / reflowSelection).

// Registry: Text-Layer-Container -> zugehoeriges endOfContent-Element.
const textLayers = new Map<HTMLElement, HTMLElement>();
let ac: AbortController | null = null;

// endOfContent zuruecksetzen: ans Ende des Layers haengen, Groesse loeschen,
// `selecting` entfernen.
function reset(end: HTMLElement, textLayer: HTMLElement): void {
  textLayer.append(end);
  end.style.width = "";
  end.style.height = "";
  textLayer.classList.remove("selecting");
}

// Fuer das Word-artige Zeilenend-Snapping: Steht der Zeiger im leeren Bereich
// RECHTS neben einer Textzeile, liefert dies das Ende dieser Zeile (letzter Span
// + Offset) zum Einrasten der Auswahl. `null`, wenn nicht zu snappen ist — also
// direkt ueber einem Wort, in einer Wortluecke (Zeiger links vom Zeilenende) oder
// nicht auf Zeilenhoehe (darunter faengt das endOfContent den vertikalen Fall).
function snapTargetAt(x: number, y: number): { node: Node; offset: number } | null {
  // Ueber echtem Text? Dann ist die native Auswahl gut genug.
  const hit = document.elementFromPoint(x, y);
  if (hit && hit.tagName === "SPAN") {
    const parent = hit.parentElement;
    if (parent && textLayers.has(parent)) return null;
  }

  // Registrierten Text-Layer auf dieser Hoehe finden (Zeiger darf rechts ueber
  // den rechten Rand hinausragen — der Nutzer zieht "einige Zentimeter rechts").
  let layer: HTMLElement | null = null;
  for (const div of textLayers.keys()) {
    const r = div.getBoundingClientRect();
    if (y >= r.top && y <= r.bottom && x >= r.left) {
      layer = div;
      break;
    }
  }
  if (!layer) return null;

  // Auf Hoehe y den Span suchen, der dem Zeiger am naechsten LINKS liegt (das
  // Textende, rechts neben das der Nutzer zieht). Nur snappen, wenn auf dieser
  // Zeile RECHTS vom Zeiger nichts mehr steht — sonst ist es eine Luecke MITTEN
  // in der Zeile (nicht abschneiden) oder eine zweite Spalte / Tabellenzelle
  // rechts daneben (nicht spaltenuebergreifend greifen).
  let last: HTMLElement | null = null;
  let lastRight = -Infinity;
  let onLine = false;
  let spanToRight = false;
  const spans = layer.getElementsByTagName("span");
  for (let i = 0; i < spans.length; i++) {
    const s = spans[i];
    const r = s.getBoundingClientRect();
    if (y < r.top || y > r.bottom) continue;
    onLine = true;
    if (x >= r.left && x <= r.right) return null; // direkt ueber einem Wort
    if (r.right < x) {
      if (r.right > lastRight) {
        lastRight = r.right;
        last = s;
      }
    } else {
      spanToRight = true; // Span rechts vom Zeiger auf gleicher Hoehe
    }
  }
  if (!onLine || !last || spanToRight) return null;

  const node = last.firstChild;
  if (!node) return null;
  return { node, offset: node.textContent?.length ?? 0 };
}

function enableGlobalListener(): void {
  if (ac) return;
  ac = new AbortController();
  const signal = ac.signal;

  let isPointerDown = false;
  // Letzte Zeigerposition waehrend eines Ziehens — Basis fuer das Zeilenend-
  // Snapping (s. snapTargetAt).
  let lastPointerX = 0;
  let lastPointerY = 0;
  let snapRaf = 0;

  // Das Snapping laeuft in requestAnimationFrame (NICHT direkt in selectionchange):
  // rAF feuert nach dem nativen Auswahl-Update, aber VOR dem Paint — so wird die
  // (mangels Zeilenbox) falsche native Zwischenauswahl nie sichtbar gemalt (kein
  // Flackern). Pro Frame nur ein rAF (Dedup ueber snapRaf).
  const scheduleSnap = () => {
    if (snapRaf) return;
    snapRaf = requestAnimationFrame(() => {
      snapRaf = 0;
      if (!isPointerDown) return;
      const sel = document.getSelection();
      if (!sel || sel.rangeCount === 0) return;
      const target = snapTargetAt(lastPointerX, lastPointerY);
      if (
        target &&
        (sel.focusNode !== target.node || sel.focusOffset !== target.offset)
      ) {
        sel.extend(target.node, target.offset);
      }
    });
  };

  document.addEventListener("pointerdown", () => { isPointerDown = true; }, { signal });
  document.addEventListener("pointerup", () => {
    isPointerDown = false;
    textLayers.forEach(reset);
  }, { signal });
  window.addEventListener("blur", () => {
    isPointerDown = false;
    textLayers.forEach(reset);
  }, { signal });
  document.addEventListener("keyup", () => {
    if (!isPointerDown) textLayers.forEach(reset);
  }, { signal });

  document.addEventListener("pointermove", (e) => {
    if (!isPointerDown) return;
    lastPointerX = e.clientX;
    lastPointerY = e.clientY;
    scheduleSnap();
  }, { signal });

  let isFirefox: boolean | undefined;
  let prevRange: Range | null = null;

  document.addEventListener("selectionchange", () => {
    const selection = document.getSelection();
    if (!selection || selection.rangeCount === 0) {
      textLayers.forEach(reset);
      return;
    }

    // Nur Layer als `selecting` markieren, die die Auswahl wirklich schneidet.
    const active = new Set<HTMLElement>();
    for (let i = 0; i < selection.rangeCount; i++) {
      const range = selection.getRangeAt(i);
      for (const div of textLayers.keys()) {
        if (!active.has(div) && range.intersectsNode(div)) active.add(div);
      }
    }
    for (const [div, endDiv] of textLayers) {
      if (active.has(div)) div.classList.add("selecting");
      else reset(endDiv, div);
    }

    // Firefox handhabt die Mehrfach-Range-Auswahl selbst korrekt; dort nur die
    // `selecting`-Klasse setzen, nicht das endOfContent umhaengen (pdf.js-Verhalten).
    // Erkennung ueber das `-moz-user-select:none` am endOfContent (nur Firefox
    // liefert dafuer einen Wert).
    const firstEnd = textLayers.values().next().value;
    if (firstEnd) {
      isFirefox ??=
        getComputedStyle(firstEnd).getPropertyValue("-moz-user-select") === "none";
    }
    if (isFirefox) return;

    const range = selection.getRangeAt(0);
    const modifyStart =
      !!prevRange &&
      (range.compareBoundaryPoints(Range.END_TO_END, prevRange) === 0 ||
        range.compareBoundaryPoints(Range.START_TO_END, prevRange) === 0);

    // Faithful port: DOM-Anker der Auswahl finden und das endOfContent direkt
    // dahinter (bzw. davor beim Rueckwaerts-Modifizieren) einsortieren. Die
    // Knoten-Traversierung ist bewusst lose (Text-/Element-Knoten gemischt).
    /* eslint-disable @typescript-eslint/no-explicit-any */
    let anchor: any = modifyStart ? range.startContainer : range.endContainer;
    if (anchor.nodeType === Node.TEXT_NODE) anchor = anchor.parentNode;
    if (!modifyStart && range.endOffset === 0) {
      do {
        while (!anchor.previousSibling) anchor = anchor.parentNode;
        anchor = anchor.previousSibling;
      } while (!anchor.childNodes.length);
    }

    const parentTextLayer: HTMLElement | null =
      anchor.parentElement?.closest(".textLayer") ?? null;
    const endDiv = parentTextLayer ? textLayers.get(parentTextLayer) : undefined;
    if (endDiv && parentTextLayer) {
      endDiv.style.width = parentTextLayer.style.width;
      endDiv.style.height = parentTextLayer.style.height;
      endDiv.style.userSelect = "text";
      anchor.parentElement.insertBefore(endDiv, modifyStart ? anchor : anchor.nextSibling);
    }
    /* eslint-enable @typescript-eslint/no-explicit-any */
    prevRange = range.cloneRange();
  }, { signal });

  // Copy-Reflow: pdf.js setzt an jedes visuelle Zeilenende ein <br>; beim Kopieren
  // wird daraus je ein \n — auch bei Umbruechen MITTEN im Satz. Wir bauen den
  // kopierten Text selbst zusammen und ersetzen die als "weich" markierten
  // Umbrueche (s. tagSoftLineBreaks) durch ein Leerzeichen, sodass Prosa als
  // fliessender Text landet und nur echte Absaetze ihren Zeilenumbruch behalten.
  document.addEventListener("copy", (e) => {
    const sel = document.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return;
    // Nur eingreifen, wenn die Auswahl KOMPLETT in EINEM Text-Layer liegt: nicht
    // teils ausserhalb (sonst normale Kopie) und nicht seitenuebergreifend (sonst
    // wuerden ueber die Seitengrenze zwei Woerter ohne Trenner verschmelzen).
    const layer = closestTextLayer(sel.anchorNode);
    if (!layer || layer !== closestTextLayer(sel.focusNode)) return;
    const text = reflowSelection(sel);
    if (!text) return;
    e.clipboardData?.setData("text/plain", text);
    e.preventDefault();
  }, { signal });
}

// Naechster registrierter Text-Layer eines Knotens (oder null).
function closestTextLayer(node: Node | null): HTMLElement | null {
  const el =
    node?.nodeType === Node.TEXT_NODE ? node.parentElement : (node as Element | null);
  const layer = (el?.closest?.(".textLayer") ?? null) as HTMLElement | null;
  return layer && textLayers.has(layer) ? layer : null;
}

// Kopierten Text aus der Auswahl bauen: Textknoten woertlich, <br> je nach
// data-soft als Leerzeichen (weicher Umbruch) oder \n (echter Umbruch).
function reflowSelection(sel: Selection): string {
  const parts: string[] = [];
  for (let i = 0; i < sel.rangeCount; i++) {
    parts.push(fragmentToText(sel.getRangeAt(i).cloneContents()));
  }
  return parts
    .join("\n")
    .replace(/[^\S\n]+/g, " ") // horizontale Whitespace-Laeufe -> ein Space
    .replace(/ ?\n ?/g, "\n") // Spaces um Umbrueche trimmen
    .replace(/\n{3,}/g, "\n\n") // hoechstens eine Leerzeile
    .trim();
}

function fragmentToText(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) return node.nodeValue ?? "";
  if (node.nodeName === "BR") {
    return (node as HTMLElement).dataset?.soft === "1" ? " " : "\n";
  }
  let out = "";
  for (let c = node.firstChild; c; c = c.nextSibling) out += fragmentToText(c);
  return out;
}

// Weiche Zeilenumbrueche im gerenderten Text-Layer markieren (data-soft="1").
// Ein Umbruch gilt als weich (mitten im Satz), wenn das erste Wort der Folgezeile
// nicht mehr in die Restbreite der aktuellen Zeile gepasst haette; sonst als hart
// (Absatz-/echter Zeilenumbruch). Skalierungsunabhaengig, da Luecke und Wortbreite
// in denselben gerenderten Pixeln gemessen werden. Muss laufen, wenn der Layer im
// DOM UND ausgelegt ist (sonst liefern die Rects 0).
export function tagSoftLineBreaks(layer: HTMLElement): void {
  // Text-Spans (ohne die markedContent-Wrapper) und <br> in Dokumentreihenfolge —
  // robust auch bei verschachteltem markedContent-Markup (tagged PDFs).
  const nodes = layer.querySelectorAll<HTMLElement>("span:not(.markedContent), br");
  const lines: HTMLElement[][] = [];
  const brs: HTMLBRElement[] = [];
  let cur: HTMLElement[] = [];
  nodes.forEach((n) => {
    if (n.nodeName === "BR") {
      lines.push(cur);
      cur = [];
      brs.push(n as HTMLBRElement);
    } else {
      cur.push(n);
    }
  });
  lines.push(cur);

  const rightOf = (l: HTMLElement[]) =>
    l.length ? Math.max(...l.map((s) => s.getBoundingClientRect().right)) : -Infinity;
  const rights = lines.map(rightOf);
  const firstWordWidths = lines.map((l) => (l.length ? firstWordWidth(l[0]) : null));
  // maxRight = Rechtskante ueber ALLE Zeilen der Seite. Bewusst konservativ: bei
  // mehrspaltigem Layout oder einem einzelnen weit-rechts stehenden Ausreisser
  // (Fusszeilen-Seitenzahl, dekorative Linie) wird maxRight zu gross -> Luecken
  // wirken gross -> im Zweifel HART (Umbruch bleibt). Nie faelschlich verbinden.
  const soft = classifySoftBreaks(rights, firstWordWidths);
  for (let i = 0; i < brs.length; i++) {
    if (soft[i]) brs[i].dataset.soft = "1";
  }
}

// Reine, DOM-freie Klassifizierung (Vitest-getestet): welche Zeilenumbrueche sind
// weich? `rights[i]` = Rechtskante von Zeile i (px; nicht-endlich = leere Zeile),
// `firstWordWidths[i]` = gerenderte Breite des ersten Wortes von Zeile i (oder
// null). Der Umbruch nach Zeile i ist weich, wenn das erste Wort von Zeile i+1
// nicht mehr in die Restbreite (maxRight - rights[i]) gepasst haette. Ergebnis[i]
// gehoert zum Umbruch nach Zeile i (Laenge = rights.length - 1).
export function classifySoftBreaks(
  rights: number[],
  firstWordWidths: (number | null)[]
): boolean[] {
  const maxRight = Math.max(...rights.filter((r) => Number.isFinite(r)));
  const soft: boolean[] = [];
  for (let i = 0; i < rights.length - 1; i++) {
    const w = firstWordWidths[i + 1];
    soft.push(
      Number.isFinite(maxRight) &&
        maxRight > 0 &&
        Number.isFinite(rights[i]) &&
        w != null &&
        w > maxRight - rights[i]
    );
  }
  return soft;
}

// Gerenderte Breite des ersten Wortes eines Spans (bis zum ersten Leerzeichen).
function firstWordWidth(span: HTMLElement): number | null {
  const t = span.firstChild;
  if (!t || t.nodeType !== Node.TEXT_NODE) return null;
  const text = t.nodeValue ?? "";
  let start = 0;
  while (start < text.length && text[start] === " ") start++;
  let end = start;
  while (end < text.length && text[end] !== " ") end++;
  if (end <= start) return null;
  const range = document.createRange();
  range.setStart(t, start);
  range.setEnd(t, end);
  return range.getBoundingClientRect().width;
}

// Einen gerenderten Text-Layer-Container fuer das Auswahl-Handling registrieren.
// Haengt das endOfContent-Element an und liefert eine Cleanup-Funktion, die den
// Layer wieder abmeldet (beim Neu-Rendern/Unmount aufrufen). Der globale Listener
// wird abgebaut, sobald kein Layer mehr registriert ist.
export function registerTextLayer(div: HTMLElement): () => void {
  const end = document.createElement("div");
  end.className = "endOfContent";
  div.append(end);
  div.addEventListener("mousedown", () => div.classList.add("selecting"));
  textLayers.set(div, end);
  enableGlobalListener();

  return () => {
    textLayers.delete(div);
    if (textLayers.size === 0) {
      ac?.abort();
      ac = null;
    }
  };
}
