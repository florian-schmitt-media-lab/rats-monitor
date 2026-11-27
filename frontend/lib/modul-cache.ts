// Der modul-lokale TTL-Cache der GCS-Loader, mit stale-while-revalidate.
//
// Warum ein eigener Baustein: Bis 2026-09-24 trug jeder Loader dasselbe
// Muster als Abschrift (Modul-Variable, Ablauf, In-Flight-Dedup, Epoche), und
// nach Ablauf der Frist WARTETE die nächste Anfrage, bis die Datei neu aus GCS
// kam. Für die Vorlagenseite sind das acht Dateien, ~50 MB, ~2 s — und bei der
// Redaktion (wenige Nutzer, Klicks mit Minuten Abstand) ist der abgelaufene
// Cache der Normalfall, nicht die Ausnahme. Jetzt bekommt die Anfrage sofort
// den alten Stand, und geladen wird im Hintergrund. Der Preis: eine
// ISR-Seite, die in diesem Moment neu rendert, kann einen bis zu 300 s alten
// Modul-Stand einbacken, also bis zu ~600 s statt ~300 s hinter GCS liegen.
//
// Warum weiter kein `unstable_cache`/`fetch({next})`: s. explorer-data.ts
// (2-MB-Grenze des Data Cache).

export type ModulCache<T> = {
  /** Frisch: aus dem Speicher. Abgelaufen: alter Stand sofort, Nachladen im Hintergrund. Leer: wartet. */
  get(): Promise<T>;
  /** Verwirft Stand und laufenden Abruf (Revalidate-Webhook): der nächste `get` wartet auf frische Daten. */
  bust(): void;
};

export function modulCache<T>(
  laden: () => Promise<T>,
  opts: {
    ttlMs: number;
    /**
     * Scheitert ein Nachladen im Hintergrund, bleibt der alte Stand; gemeldet
     * wird hier, höchstens einmal je `ttlMs`. Bei einer GCS-Störung stößt
     * sonst jede Anfrage ein neues Nachladen an, und jedes wäre eine Mail.
     */
    fehler: (err: unknown) => void | Promise<void>;
    /**
     * Führt das Nachladen im Hintergrund aus. In den Loadern `nachDerAntwort`
     * (lib/nach-der-antwort, `after` aus next/server): auf Vercel friert die
     * Instanz nach der Antwort ein, ein losgelassenes Promise bliebe mitten im
     * Download stehen. Default: sofort starten (Tests, Skripte).
     */
    hintergrund?: (job: () => Promise<void>) => void;
    /** Ab wann ein geplantes oder laufendes Nachladen als hängend gilt und neu startet. */
    haengtNachMs?: number;
    /**
     * Ist `data` ein leerer Stand? Mehrere Loader melden einen Ladefehler
     * selbst und liefern dann `{}`/`[]`. Ein leerer Wert ersetzt nie einen
     * gefüllten (Projektregel): der alte Stand bleibt, abgelaufen, und der
     * nächste Zugriff versucht es wieder.
     */
    leer?: (data: T) => boolean;
    jetzt?: () => number;
  },
): ModulCache<T> {
  const jetzt = opts.jetzt ?? Date.now;
  const hintergrund = opts.hintergrund ?? ((job) => void job());
  const haengtNach = opts.haengtNachMs ?? 60_000;
  let stand: { data: T; bis: number } | null = null;
  let laeuft: Promise<T> | null = null;
  let laeuftSeit = 0;
  let geplantSeit: number | null = null;
  // Ein Abruf, der VOR einem bust gestartet ist, darf danach nichts mehr schreiben.
  let epoche = 0;
  let gemeldetBis = -Infinity;

  function starte(): Promise<T> {
    const start = epoche;
    const p = laden()
      .then((data) => {
        if (start !== epoche) return data;
        if (stand && opts.leer?.(data) && !opts.leer(stand.data)) return stand.data;
        stand = { data, bis: jetzt() + opts.ttlMs };
        return data;
      })
      .finally(() => {
        if (laeuft === p) laeuft = null;
      });
    laeuft = p;
    laeuftSeit = jetzt();
    return p;
  }

  function nachladen() {
    geplantSeit = jetzt();
    hintergrund(() => {
      geplantSeit = null;
      return starte().then(
        () => undefined,
        (err) => {
          if (jetzt() < gemeldetBis) return;
          gemeldetBis = jetzt() + opts.ttlMs;
          return opts.fehler(err);
        },
      );
    });
  }

  return {
    async get() {
      if (stand && jetzt() < stand.bis) return stand.data;
      if (stand) {
        const seit = geplantSeit ?? (laeuft ? laeuftSeit : null);
        if (seit === null || jetzt() - seit > haengtNach) nachladen();
        return stand.data;
      }
      return laeuft ?? starte();
    },
    bust() {
      stand = null;
      laeuft = null;
      geplantSeit = null;
      epoche++;
    },
  };
}
