import Link from "next/link";
import { Info } from "lucide-react";

// Die Seite kann „nie erfasst" nicht von „aus dem Zeitfenster gefallen"
// unterscheiden — der Index kennt nur, was drin ist. Der Text nennt deshalb das
// Fenster als wahrscheinlichste Ursache, behauptet es aber nicht.
export default function NichtGefunden() {
  return (
    <div className="wrap vorlage-wrap">
      <section className="kachel">
        <div className="sitz-leer">
          <Info className="ic" aria-hidden="true" />
          <div>
            <b>Diese Vorlage liegt nicht im Ratsmonitor.</b>
            <p>
              Der Ratsmonitor hält die Dokumente der letzten rund zwölf Monate.
              Ältere Vorlagen fallen aus diesem Fenster heraus. Im
              Ratsinformationssystem der Kommune bleibt die Vorlage auffindbar.
            </p>
            <Link className="btn btn-sm" href="/explorer">
              Zum Explorer
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
