// STORYALARM_LOCAL_DIR (Entwicklung, Abnahme): ein lokaler Ordner im Layout
// des Bucket-Prefixes `storyalarm/`. Er darf den Ordner `storyalarm/` selbst
// enthalten (`<dir>/storyalarm/index/…`) oder direkt dessen Inhalt
// (`<dir>/index/…`). Eine Stelle für Loader und Nutzerzustand, damit beide
// dieselbe Wurzel nehmen. Node-only.

export async function lokaleWurzel(dir: string): Promise<string> {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");
  const mit = path.join(dir, "storyalarm");
  try {
    if ((await fs.stat(mit)).isDirectory()) return mit;
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code !== "ENOENT") throw err;
  }
  return dir;
}
