// analytics: reine Anzeige der Stärke, keine Interaktion

// Stärke als drei Balken plus Wort, ohne Farbe: fast alle Funde sind stark,
// und Rot gehört „neu“ (Variante 6).
import { staerkeBalken, staerkeWort, type Staerke } from "@/lib/storyalarm";

export default function StaerkeAnzeige({ staerke, fett = false }: { staerke: Staerke; fett?: boolean }) {
  const an = staerkeBalken(staerke);
  return (
    <span className={`sa-staerke${fett ? " is-fett" : ""}`} title={`Stärke der Beleglage: ${staerkeWort(staerke)}`}>
      <span className="sa-balken" aria-hidden="true">
        {[1, 2, 3].map((i) => (
          <i key={i} className={i <= an ? "is-an" : undefined} />
        ))}
      </span>
      {staerkeWort(staerke)}
    </span>
  );
}
