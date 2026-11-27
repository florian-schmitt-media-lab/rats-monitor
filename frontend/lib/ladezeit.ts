// Ladezeit der GCS-Indexe im Vercel-Log.
//
// Warum: Eine kalte Instanz lädt ~50 MB Index, bevor die erste Seite rendert,
// und das ist der Normalfall bei der Redaktion (wenige Nutzer, lange Pausen).
// Von außen sieht man nur die Gesamtzeit einer Antwort; welche Datei wie lange
// braucht und ob die Instanz frisch war, steht erst hier. Geschrieben wird nur
// beim tatsächlichen Laden (Cache-Fehlschuss), also höchstens einmal je Datei,
// Instanz und TTL. Auslesen: `.claude/skills/kaltstart-messen`.

/**
 * Liest `res` als JSON und schreibt Datei, Dauer, Größe und das Alter des
 * Prozesses beim Start des Ladens ins Log. Ein kleines Alter heißt: die
 * Instanz war kalt, und die Zeit bis dahin ist ihr Start.
 */
export async function jsonMitLadezeit(res: Response, seit: number): Promise<unknown> {
  const data: unknown = await res.json();
  const datei = res.url.replace(/^.*\/data\//, "");
  const mb = Number(res.headers.get("content-length") ?? 0) / 1e6;
  console.info(
    `[gcs-laden] ${datei} ${Date.now() - seit} ms ${mb.toFixed(1)} MB prozess ${(process.uptime() - (Date.now() - seit) / 1000).toFixed(1)} s`,
  );
  return data;
}
