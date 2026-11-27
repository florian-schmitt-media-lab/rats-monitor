// Ladezustand des Explorers — an zwei Stellen: als Route-Hülle (Next rendert
// sie beim Navigieren sofort) und als Platzhalter in `explorer-laden.tsx`,
// solange die Teile aus `/api/explorer-aktuell/[gebiet]/[teil]` unterwegs sind.
//
// Die Hülle spiegelt bewusst das echte Layout (Kopf, klebende Filterleiste,
// Ergebnisliste), damit beim Eintreffen der Daten nichts springt.

/** Ein grauer Platzhalter-Balken. `w` als CSS-Breite, `h` in Pixeln. */
function Balken({ w, h = 12 }: { w: string; h?: number }) {
  return <span className="skel-bar" style={{ width: w, height: h }} aria-hidden="true" />;
}

export default function Loading() {
  return (
    <div className="skel" role="status" aria-live="polite">
      <span className="visually-hidden">Explorer wird geladen …</span>

      <div className="exp-kopf">
        <div className="exp-kopf-titel">
          <h1>Explorer</h1>
          <span className="exp-kopf-stand">wird geladen …</span>
        </div>
        <div className="stats">
          {[0, 1, 2].map((i) => (
            <div className="stat" key={i}>
              <Balken w="52px" h={20} />
              <Balken w="76px" h={9} />
            </div>
          ))}
        </div>
      </div>

      <div className="fl-zone">
        <div className="fl-leiste">
          <Balken w="300px" h={36} />
          {["96px", "92px", "112px", "100px", "150px", "96px", "112px"].map((w, i) => (
            <Balken key={i} w={w} h={36} />
          ))}
        </div>
      </div>

      <div className="exp-layout">
        <main>
          {[0, 1, 2, 3, 4].map((i) => (
            <div className="card" key={i}>
              <div className="meta">
                <Balken w="150px" h={19} />
                <Balken w="92px" h={19} />
                <Balken w="118px" h={19} />
              </div>
              <Balken w="62%" h={17} />
              <Balken w="34%" h={11} />
              <Balken w="88%" h={11} />
              <Balken w="70%" h={11} />
            </div>
          ))}
        </main>
      </div>
    </div>
  );
}
