import { getPerson } from "@/lib/personen-data";
import { PersonProfile } from "@/app/components/PersonProfile";
import { PersonModal } from "@/app/components/PersonModal";

// Intercepting-Route: aus dem Explorer heraus wird /person/<id> als Overlay
// gezeigt (Kontext bleibt). Direkter Aufruf/Refresh rendert stattdessen die
// vollstaendige Seite app/person/[id]/page.tsx.
export default async function InterceptedPerson({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const person = await getPerson(id);
  if (!person) return null;
  return (
    <PersonModal>
      <PersonProfile person={person} imModal />
    </PersonModal>
  );
}
