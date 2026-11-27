import { Info } from "lucide-react";
import type { GebietKey, PlatzhalterGruppe } from "@/lib/regionen";

// Die Liste eines noch nicht erfassten Gebiets: rein informativ, ausgegraut,
// NICHT klickbar. Bewusst keine Links auf die RIS-Portale — ein Klick würde
// suggerieren, hier gäbe es schon etwas zu holen.
//
// Der Satz „an deiner jetzigen Auswahl ändert sich dadurch nichts" ist der
// Kern — und er stimmt hier auch dann noch, seit der Umschalter das Gebiet
// wirklich wechselt: ein GEPLANTES Gebiet lässt sich nur ansehen, übernommen
// wird es nicht (es gäbe darin nichts zu sehen). Ohne die Ansage liest sich ein
// leeres Panel wie ein Gebiet, das man gerade verloren hat.

export default function RegionPlatzhalterListe({
  gebiet,
  gruppen,
}: {
  gebiet: GebietKey;
  gruppen: PlatzhalterGruppe[];
}) {
  return (
    <div className="region-platzhalter" id={`region-panel-${gebiet}`}>
      <p className="region-hinweis">
        <Info className="ic" aria-hidden="true" />
        <span>
          <b>In Vorbereitung.</b> Diese Kommunen werden noch nicht erfasst.
          Sobald sie im Ratsmonitor stehen, kannst du sie hier auswählen. An
          deiner jetzigen Auswahl ändert sich dadurch nichts.
        </span>
      </p>
      {gruppen.map((gruppe) => (
        <section key={gruppe.titel} className="region-gruppe">
          <h3 className="region-gruppe-titel">
            {gruppe.titel} <span className="cnt">{gruppe.kommunen.length}</span>
          </h3>
          <ul className="region-kommunen">
            {gruppe.kommunen.map((k) => (
              <li key={k.name} aria-disabled="true">
                <span className="region-kommune-name">{k.name}</span>
                {k.hinweis && <span className="region-kommune-hinweis">{k.hinweis}</span>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
