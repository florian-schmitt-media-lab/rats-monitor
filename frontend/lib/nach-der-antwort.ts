import { after } from "next/server";

// Hintergrund-Arbeit, die die Antwort nicht aufhalten soll, aber zu Ende
// laufen muss: auf Vercel friert die Instanz nach der Antwort ein, ein
// losgelassenes Promise bliebe mitten im GCS-Download stehen. `after` hält die
// Instanz am Leben, bis der Job fertig ist (auch beim ISR-Neurendern,
// after.md). Außerhalb eines Request-Kontexts (Skripte, Tests) wirft `after`;
// dann läuft der Job sofort.
export function nachDerAntwort(job: () => Promise<void>): void {
  try {
    after(job);
  } catch {
    void job();
  }
}
