// Schritt 4: projizierte Kartendateien für „Mein Gebiet" (frontend/public/karten/)
// plus Kontroll-SVGs (.arbeit/kontrolle/, nicht öffentlich) und Selbstprüfung.
//
// Projektion: Web-Mercator, planar gerechnet (eigene geoTransform, damit die
// Ringorientierung der TopoJSON-Daten keine Rolle spielt). Jedes Gebiet wird
// mit 4 % Rand auf 1000 Einheiten Breite eingepasst (Gemeinden des Gebiets ohne
// Helgoland), die Übersicht auf die vier Nordländer. Koordinaten 1 Nachkommastelle.
//
// Aufruf: node 04_ausgabe.mjs <arbeitsordner .arbeit> <zielordner public/karten>

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [ARB, ZIEL] = process.argv.slice(2).map((p) => resolve(p));
const ZW = join(ARB, "zw");
const KONTROLLE = join(ARB, "kontrolle");
const REPO = join(dirname(ZIEL), "..", "..");
const NM = join(ARB, "tools/node_modules");
const require = createRequire(join(ARB, "tools/package.json"));
const topojson = require(join(NM, "topojson-client/dist/topojson-client.js"));
const { geoPath, geoTransform } = await import(pathToFileURL(join(NM, "d3-geo/src/index.js")));
const polylabel = (await import(pathToFileURL(join(NM, "polylabel/polylabel.js")))).default;

const BREITE = 1000;
const RAND = 16;
const QUELLE = "© GeoBasis-DE / BKG (2026), Daten verändert";
const GEBIETE = ["osnabrueck", "sh", "friesland", "emsland", "pinneberg", "steinburg", "aurich"];
const NAH_RAND = 0.25; // Nachbarn, deren bbox den um 25 % je Seite erweiterten Ausschnitt schneidet
const GRENZT_ABSTAND = 6; // Eckpunkt näher als 6 Einheiten am Gebietsumriss => grenzt
const BUDGET_GEBIET = 200 * 1024;
const BUDGET_UEBERSICHT = 120 * 1024;
const ORTE = [["02000000", "Hamburg"], ["04011000", "Bremen"]];
const MIT_MITGLIEDERN = new Set(["samtgemeinde", "amt", "verwaltungsgemeinschaft"]);

const lies = (f) => JSON.parse(readFileSync(f, "utf8"));
const zuordnung = lies(join(ZW, "zuordnung.json"));
const kreisName = Object.fromEntries(
  lies(join(ZW, "attr_KRS.json"))
    .filter((r) => r.GF === 4)
    .map((r) => [r.AGS, r.BEZ === "Kreisfreie Stadt" ? `Stadt ${r.GEN}` : `${r.BEZ} ${r.GEN}`])
);
mkdirSync(ZIEL, { recursive: true });
mkdirSync(KONTROLLE, { recursive: true });

// --- Projektion -------------------------------------------------------------
const merc = (lon, lat) => [(lon * Math.PI) / 180, Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))];
const rohPfad = geoPath(geoTransform({ point(x, y) { this.stream.point(...merc(x, y)); } }));

function ansicht(features, randAnteil) {
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const f of features) {
    const [[a, b], [c, d]] = rohPfad.bounds(f);
    x0 = Math.min(x0, a); y0 = Math.min(y0, b); x1 = Math.max(x1, c); y1 = Math.max(y1, d);
  }
  const dx = (x1 - x0) * randAnteil, dy = (y1 - y0) * randAnteil;
  x0 -= dx; x1 += dx; y0 -= dy; y1 += dy;
  const k = (BREITE - 2 * RAND) / (x1 - x0);
  const hoehe = Math.round((y1 - y0) * k + 2 * RAND);
  const proj = (lon, lat) => {
    const [mx, my] = merc(lon, lat);
    return [RAND + (mx - x0) * k, RAND + (y1 - my) * k];
  };
  const path = geoPath(geoTransform({ point(x, y) { this.stream.point(...proj(x, y)); } })).digits(1);
  return { path, proj, hoehe };
}

const r1 = (v) => Math.round(v * 10) / 10;

function flaeche(ring) {
  let s = 0;
  for (let i = 0, n = ring.length; i < n; i++) {
    const [x1, y1] = ring[i], [x2, y2] = ring[(i + 1) % n];
    s += x1 * y2 - x2 * y1;
  }
  return s / 2;
}

// Punkt größter Innendistanz im größten Teilpolygon: liegt sicher innen
function labelPunkt(view, f) {
  const g = f.geometry;
  const polys = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
  let best = null, bestA = -1;
  for (const p of polys) {
    const ringe = p.map((ring) => ring.map(([lon, lat]) => view.proj(lon, lat)));
    const a = Math.abs(flaeche(ringe[0]));
    if (a > bestA) { bestA = a; best = ringe; }
  }
  const pt = polylabel(best, 0.5);
  return [r1(pt[0]), r1(pt[1])];
}

const flaechenEintrag = (view, f) => ({
  d: view.path(f),
  label: labelPunkt(view, f),
  bbox: view.path.bounds(f).flat().map(r1),
});

// --- Grenzt-Test: Eckpunkte gegen den Gebietsumriss (Raster, Zelle 10) -------
const punkte = (d) => {
  const z = (d.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
  const p = [];
  for (let i = 0; i + 1 < z.length; i += 2) p.push([z[i], z[i + 1]]);
  return p;
};
function grenztTester(umrissD) {
  const ZELLE = 10, gitter = new Map();
  for (const [x, y] of punkte(umrissD)) {
    const k = `${Math.floor(x / ZELLE)},${Math.floor(y / ZELLE)}`;
    if (!gitter.has(k)) gitter.set(k, []);
    gitter.get(k).push([x, y]);
  }
  return (d) => {
    for (const [x, y] of punkte(d)) {
      const cx = Math.floor(x / ZELLE), cy = Math.floor(y / ZELLE);
      for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) {
        for (const [px, py] of gitter.get(`${cx + i},${cy + j}`) || []) {
          if ((px - x) ** 2 + (py - y) ** 2 < GRENZT_ABSTAND ** 2) return true;
        }
      }
    }
    return false;
  };
}

// --- Kontroll-SVG -----------------------------------------------------------
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const FARBEN = ["#d9e8f5", "#f6e2c4", "#dcefd8", "#efd9ec", "#fbf3c4", "#d6efef", "#f3d6d6", "#e4e0f4", "#e9ecd2", "#f9dfcf"];
function text(x, y, s, size, extra = "") {
  return `<text x="${x}" y="${y}" font-size="${size}" text-anchor="middle" dominant-baseline="middle" paint-order="stroke" stroke="#fff" stroke-width="${size / 4}" stroke-linejoin="round" ${/fill=/.test(extra) ? "" : 'fill="#222" '}${extra}>${esc(s)}</text>`;
}
function kontrolle(datei, [vx, vy, vw, vh], inhalt) {
  const px = 1400, ph = Math.round((vh / vw) * px);
  writeFileSync(join(KONTROLLE, datei),
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vx} ${vy} ${vw} ${vh}" width="${px}" height="${ph}" font-family="Helvetica, Arial, sans-serif">
<rect x="${vx}" y="${vy}" width="${vw}" height="${vh}" fill="#eef3f7"/>
${inhalt}
</svg>`);
}

// --- Prüfquellen aus dem Frontend (unabhängig von Schritt 2 gelesen) ----------
function tsBlock(text, name) {
  const m = new RegExp(`const ${name}\\b[^=]*=\\s*\\[`).exec(text);
  if (!m) throw new Error(`${name} nicht gefunden`);
  let tiefe = 0;
  for (let j = m.index + m[0].length - 1; j < text.length; j++) {
    if (text[j] === "[") tiefe++;
    else if (text[j] === "]" && --tiefe === 0) return text.slice(m.index, j + 1);
  }
  throw new Error(`${name}: Klammer nicht geschlossen`);
}
const regionenTs = readFileSync(join(REPO, "frontend/lib/regionen.ts"), "utf8");
const filterTs = readFileSync(join(REPO, "frontend/lib/filter-sort.ts"), "utf8");
const PLATZHALTER = { sh: "SH", friesland: "FRIESLAND", emsland: "EMSLAND", pinneberg: "PINNEBERG", steinburg: "STEINBURG", aurich: "AURICH" };
const sollFacetten = { osnabrueck: [] };
for (const m of tsBlock(regionenTs, "REGIONEN").matchAll(/kommunen:\s*\[([^\]]*)\]/g)) {
  sollFacetten.osnabrueck.push(...[...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1]));
}
for (const [g, c] of Object.entries(PLATZHALTER)) {
  sollFacetten[g] = [...tsBlock(regionenTs, `${c}_PLATZHALTER`).matchAll(/name:\s*"([^"]+)"/g)].map((x) => x[1]);
}
const sollSamtgemeinden = [...tsBlock(filterTs, "SAMTGEMEINDEN").matchAll(/top:\s*"([^"]+)",\s*members:\s*\[([^\]]*)\]/g)]
  .map((m) => ({ top: m[1], members: [...m[2].matchAll(/"([^"]+)"/g)].map((x) => x[1]).filter((x) => x !== m[1]) }));
const fehler = [];

// --- Übersicht ----------------------------------------------------------------
{
  const basis = lies(join(ZW, "uebersicht_basis.topo.json"));
  const nb = lies(join(ZW, "nachbarlaender.topo.json"));
  const fc = (t, n) => topojson.feature(t, t.objects[n]).features;
  const laender = fc(basis, "laender"), gebiete = fc(basis, "gebiete");
  const klickflaechen = fc(basis, "klickflaechen");
  const nachbarn = fc(nb, Object.keys(nb.objects)[0]);
  const view = ansicht(laender, 0.02);
  // Ausschnitt: alle Gebiete mit 8 % Rand
  const bb = gebiete.map((f) => view.path.bounds(f));
  let [x0, y0, x1, y1] = [Math.min(...bb.map((b) => b[0][0])), Math.min(...bb.map((b) => b[0][1])),
    Math.max(...bb.map((b) => b[1][0])), Math.max(...bb.map((b) => b[1][1]))];
  const dx = (x1 - x0) * 0.08, dy = (y1 - y0) * 0.08;
  x0 = Math.max(0, x0 - dx); y0 = Math.max(0, y0 - dy); x1 = Math.min(BREITE, x1 + dx); y1 = Math.min(view.hoehe, y1 + dy);
  const ausschnitt = [Math.floor(x0), Math.floor(y0), Math.ceil(x1 - x0), Math.ceil(y1 - y0)];
  const pk = lies(join(ZW, "attr_PK.json"));
  const daten = {
    v: 1,
    quelle: QUELLE,
    breite: BREITE,
    hoehe: view.hoehe,
    ausschnitt,
    land: [...nachbarn, ...laender].map((f) => view.path(f)).filter(Boolean),
    gebiete: GEBIETE.map((g) => {
      const f = gebiete.find((x) => x.properties.gebiet === g);
      if (!f) throw new Error(`Übersicht: Gebiet ${g} fehlt`);
      const e = flaechenEintrag(view, f);
      const hit = klickflaechen.find((x) => x.properties.gebiet === g);
      return { gebiet: g, d: e.d, hit: hit ? view.path(hit) : e.d, label: e.label, bbox: e.bbox };
    }),
    orte: ORTE.map(([ags, name]) => {
      const kand = pk.filter((r) => r.AGS === ags);
      const r = kand.find((x) => x.OTL === x.GEN) || kand[0];
      return { name, punkt: view.proj(r.LON_DEZ, r.LAT_DEZ).map(r1) };
    }),
  };
  const json = JSON.stringify(daten);
  writeFileSync(join(ZIEL, "uebersicht.json"), json);
  console.log(`uebersicht.json ${(json.length / 1024).toFixed(1)} KB`);
  if (json.length > BUDGET_UEBERSICHT) fehler.push(`uebersicht.json über Budget (${json.length} B)`);

  const FARBE = { osnabrueck: "#4e79a7", sh: "#59a14f", friesland: "#f28e2b", emsland: "#b07aa1", pinneberg: "#e15759", steinburg: "#edc948", aurich: "#9c755f" };
  let s = daten.land.map((d) => `<path d="${d}" fill="#fbfaf6" stroke="#9aa3ad" stroke-width="0.6"/>`).join("\n");
  s += daten.gebiete.map((g) => `<path d="${g.hit}" fill="none" stroke="${FARBE[g.gebiet]}" stroke-dasharray="4 3"/><path d="${g.d}" fill="${FARBE[g.gebiet]}" fill-opacity="0.6" stroke="${FARBE[g.gebiet]}"/>`).join("\n");
  s += daten.gebiete.map((g) => text(g.label[0], g.label[1], g.gebiet, 12, 'font-weight="bold"')).join("\n");
  s += daten.orte.map((o) => `<circle cx="${o.punkt[0]}" cy="${o.punkt[1]}" r="3"/>` + text(o.punkt[0], o.punkt[1] - 9, o.name, 11)).join("\n");
  s += `<rect x="${ausschnitt[0]}" y="${ausschnitt[1]}" width="${ausschnitt[2]}" height="${ausschnitt[3]}" fill="none" stroke="#c0392b" stroke-dasharray="6 4"/>`;
  s += `<text x="8" y="${view.hoehe - 8}" font-size="11">${esc(QUELLE)}</text>`;
  kontrolle("uebersicht.svg", [0, 0, BREITE, view.hoehe], s);
}

// --- Gebiete ----------------------------------------------------------------
const bericht = {};
for (const g of GEBIETE) {
  const topo = lies(join(ZW, `gebiet-${g}.topo.json`));
  const fc = (n) => topojson.feature(topo, topo.objects[n]).features;
  const alle = fc("gem"), einheitenF = fc("einheiten"), gebietF = fc("gebiete");
  const imGebiet = alle.filter((f) => f.properties.gebiet === g);
  const view = ansicht(imGebiet, 0.04);
  const W = BREITE, H = view.hoehe;
  const nahBox = [-W * NAH_RAND, -H * NAH_RAND, W * (1 + NAH_RAND), H * (1 + NAH_RAND)];
  const schneidet = (b) => !(b[2] < nahBox[0] || b[0] > nahBox[2] || b[3] < nahBox[1] || b[1] > nahBox[3]);
  const fac = Object.fromEntries(zuordnung.gebiete[g].facetten.map((f, i) => [f.facette, { ...f, i }]));
  const gemNachAgs = new Map(alle.map((f) => [f.properties.AGS, f]));

  const umriss = view.path(gebietF[0]);
  const grenzt = grenztTester(umriss);

  const einheiten = einheitenF
    .map((f) => {
      const p = f.properties, z = fac[p.facette];
      if (!z) throw new Error(`${g}: Einheit ${p.facette} nicht in zuordnung.json`);
      const mitglieder = MIT_MITGLIEDERN.has(p.typ)
        ? z.mitglieder.map((m) =>
            m.ebene === "verwaltung"
              ? { name: m.name, verwaltung: true }
              : m.ausserhalb
                ? { name: m.name, ausserhalb: m.ausserhalb }
                : { name: m.name, ags: m.ags })
        : [];
      return { facette: p.facette, typ: p.typ, ebene: p.ebene, ...flaechenEintrag(view, f), mitglieder, _i: z.i };
    })
    .sort((a, b) => (a.ebene === b.ebene ? a._i - b._i : a.ebene === "kreis" ? -1 : 1))
    .map(({ _i, ...rest }) => rest);

  const gemeinden = {};
  for (const e of einheiten) {
    for (const m of e.mitglieder) {
      if (!m.ags || gemeinden[m.ags]) continue;
      const f = gemNachAgs.get(m.ags);
      if (!f) { fehler.push(`${g}: Mitglied ${m.name} (${m.ags}) von ${e.facette} ohne Fläche`); continue; }
      gemeinden[m.ags] = { name: m.name, ...flaechenEintrag(view, f) };
    }
  }

  // Nicht erfasste Gemeinden: Nachbarn im erweiterten Ausschnitt + im Gebiet ohne eigene Facette
  const nahF = alle.filter((f) => {
    const p = f.properties;
    if (p.einheit) return false; // erfasst (eigene Facette oder Mitglied einer erfassten Einheit)
    return p.gebiet === g || schneidet(view.path.bounds(f).flat());
  });
  const nahAgs = new Set(nahF.map((f) => f.properties.AGS));
  // Weit abgesetzte Teilflächen (Hamburgs Neuwerk/Scharhörn vor der Elbmündung)
  // liegen außerhalb des erweiterten Ausschnitts und fallen weg, sonst sprengen
  // sie bbox und Zoom.
  const nurImAusschnitt = (f) => {
    if (f.geometry.type !== "MultiPolygon") return f;
    const teile = f.geometry.coordinates.filter((poly) =>
      schneidet(view.path.bounds({ type: "Polygon", coordinates: poly }).flat()));
    return teile.length ? { ...f, geometry: { type: "MultiPolygon", coordinates: teile } } : f;
  };
  const nah = nahF
    .map((f) => {
      const p = f.properties, e = flaechenEintrag(view, p.gebiet === g ? f : nurImAusschnitt(f));
      return {
        ags: p.AGS, name: p.GEN, kreis: kreisName[p.KRS] || p.KRS, d: e.d, label: e.label, bbox: e.bbox,
        grenzt: grenzt(e.d), ...(p.gebiet === g ? { imGebiet: true } : {}),
      };
    })
    .sort((a, b) => a.kreis.localeCompare(b.kreis, "de") || a.name.localeCompare(b.name, "de"));

  // Umgebung: Kreis- und Landesgrenzen außerhalb der erfassten Fläche, als Linie
  const sichtbar = (o) => o.properties.gebiet === g || nahAgs.has(o.properties.AGS);
  const erfasst = (o) => o.properties.gebiet === g && !o.properties.kontext;
  const grenze = (land) => view.path(topojson.mesh(topo, topo.objects.gem, (a, b) =>
    a !== b && sichtbar(a) && sichtbar(b) && !erfasst(a) && !erfasst(b)
    && a.properties.KRS !== b.properties.KRS && (a.properties.LAND !== b.properties.LAND) === land));
  const umgebung = [
    { name: "Kreisgrenze", d: grenze(false) },
    { name: "Landesgrenze", d: grenze(true) },
  ].filter((u) => u.d);

  const daten = { v: 1, gebiet: g, quelle: QUELLE, breite: W, hoehe: H, umriss, einheiten, gemeinden, umgebung, nah };
  const json = JSON.stringify(daten);
  writeFileSync(join(ZIEL, `${g}.json`), json);
  if (json.length > BUDGET_GEBIET) fehler.push(`${g}.json über Budget (${json.length} B)`);

  // Prüfungen
  const vorhanden = new Set(einheiten.map((e) => e.facette));
  for (const f of sollFacetten[g]) if (!vorhanden.has(f)) fehler.push(`${g}: Facette ${f} ohne Einheit`);
  for (const sg of sollSamtgemeinden) {
    const e = einheiten.find((x) => x.facette === sg.top);
    if (!e) { if (sollFacetten[g].includes(sg.top)) fehler.push(`${g}: ${sg.top} fehlt`); continue; }
    for (const name of sg.members) {
      const m = e.mitglieder.find((x) => x.name === name);
      if (!m || !gemeinden[m.ags]) fehler.push(`${g}: ${sg.top} Mitglied ${name} ohne Gemeinde-Pfad`);
    }
  }
  for (const e of einheiten) if (!e.d) fehler.push(`${g}: ${e.facette} ohne d`);
  bericht[g] = {
    kb: +(json.length / 1024).toFixed(1),
    einheiten: einheiten.length,
    gemeinden: Object.keys(gemeinden).length,
    nah: nah.length,
    imGebiet: nah.filter((n) => n.imGebiet).length,
    grenzt: nah.filter((n) => n.grenzt).length,
    anteil: Object.fromEntries(["umriss", "einheiten", "gemeinden", "umgebung", "nah"].map((k) => [k, +(JSON.stringify(daten[k]).length / 1024).toFixed(1)])),
  };

  // Kontroll-SVG: erweiterter Ausschnitt, Rahmen = breite × hoehe
  const farbe = {};
  einheiten.filter((e) => e.ebene !== "kreis").forEach((e, i) => (farbe[e.facette] = FARBEN[i % FARBEN.length]));
  const sw = W / 700;
  let s = nah.map((n) => `<path d="${n.d}" fill="${n.imGebiet ? "#c9c9c9" : n.grenzt ? "#d8d8d8" : "#e8e8e8"}" stroke="#fff" stroke-width="${sw * 0.6}"/>`).join("\n");
  s += einheiten.filter((e) => e.ebene !== "kreis").map((e) => `<path d="${e.d}" fill="${farbe[e.facette]}" stroke="none"/>`).join("\n");
  s += Object.values(gemeinden).map((m) => `<path d="${m.d}" fill="none" stroke="#8a96a3" stroke-width="${sw * 0.5}"/>`).join("\n");
  s += umgebung.map((u) => `<path d="${u.d}" fill="none" stroke="${u.name === "Landesgrenze" ? "#6b4c9a" : "#7d8792"}" stroke-width="${sw * (u.name === "Landesgrenze" ? 2.2 : 1)}"/>`).join("\n");
  s += einheiten.filter((e) => e.ebene !== "kreis").map((e) => `<path d="${e.d}" fill="none" stroke="#33414e" stroke-width="${sw * 1.2}"/>`).join("\n");
  s += einheiten.filter((e) => e.ebene === "kreis").map((e) => `<path d="${e.d}" fill="none" stroke="#c0392b" stroke-width="${sw * 2}" stroke-dasharray="${sw * 7} ${sw * 4}"/>`).join("\n");
  s += `<path d="${umriss}" fill="none" stroke="#000" stroke-width="${sw * 2.4}"/>`;
  s += Object.values(gemeinden).map((m) => text(m.label[0], m.label[1], m.name.replace(/^(Gemeinde|Stadt) /, ""), sw * 7, 'fill="#55606b"')).join("\n");
  s += nah.map((n) => text(n.label[0], n.label[1], n.name, sw * 7, `fill="${n.imGebiet ? "#333" : "#888"}"`)).join("\n");
  s += einheiten.filter((e) => e.ebene !== "kreis").map((e) => text(e.label[0], e.label[1], e.facette, sw * 11, 'font-weight="bold"')).join("\n");
  s += `<rect x="0" y="0" width="${W}" height="${H}" fill="none" stroke="#0a7" stroke-width="${sw * 1.5}" stroke-dasharray="${sw * 10} ${sw * 5}"/>`;
  s += `<text x="${nahBox[0] + 10 * sw}" y="${nahBox[1] + 20 * sw}" font-size="${16 * sw}" font-weight="bold">${esc(g)}: ${nah.length} nah (${bericht[g].imGebiet} im Gebiet), ${(json.length / 1024).toFixed(0)} KB · grün = breite×hoehe · rot = Kreis-Facette</text>`;
  kontrolle(`${g}.svg`, [nahBox[0], nahBox[1], nahBox[2] - nahBox[0], nahBox[3] - nahBox[1]], s);
}

console.table(Object.fromEntries(Object.entries(bericht).map(([g, b]) => [g, { ...b, anteil: JSON.stringify(b.anteil) }])));
if (fehler.length) {
  console.error("Prüfung fehlgeschlagen:\n- " + fehler.join("\n- "));
  process.exit(1);
}
console.log("Prüfung ok: jede Facette hat eine Einheit, jedes Samtgemeinde-Mitglied einen Gemeinde-Pfad, Budgets eingehalten.");
