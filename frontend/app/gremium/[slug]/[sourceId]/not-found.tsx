import Link from "next/link";
import { Info } from "lucide-react";

// Die Gremien-Stammdaten kommen aus dem wöchentlichen Personen-Job. Ein
// Gremium, das im Ratsinformationssystem umbenannt oder aufgelöst wurde, fällt
// beim nächsten Lauf aus dem Index — ein alter Link zeigt dann hierher. Der
// Text nennt das als wahrscheinlichste Ursache, behauptet es aber nicht.
export default function NichtGefunden() {
  return (
    <div className="wrap gremium-wrap">
      <section className="kachel">
        <div className="sitz-leer">
          <Info className="ic" aria-hidden="true" />
          <div>
            <b>Dieses Gremium liegt nicht im Ratsmonitor.</b>
            <p>
              Die Gremien werden wöchentlich aus den Ratsinformationssystemen
              gelesen. Wurde ein Gremium dort umbenannt oder aufgelöst, führt ein
              älterer Link ins Leere. Über die Mandatsträger ist die Besetzung
              weiterhin auffindbar.
            </p>
            <Link className="btn btn-sm" href="/personen">
              Zu den Mandatsträgern
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
