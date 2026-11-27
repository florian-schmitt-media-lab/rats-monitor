// Passwortgeschützte Feedback-Übersicht (/feedback). Der Zugriff wird vom
// proxy.ts abgesichert (Redirect zu /login ohne gültiges Cookie). Diese
// Server-Component lädt die Feedbacks live aus dem privaten GCS-Bucket und
// übergibt sie an die Client-Component (Löschen + Screenshot-Lightbox).

import { listFeedback, isFeedbackStoreConfigured } from "@/lib/feedback-store";
import FeedbackAdminClient from "@/app/components/FeedbackAdminClient";

// Immer frisch aus GCS lesen (kein Caching der Feedback-Liste).
export const dynamic = "force-dynamic";

export default async function FeedbackPage() {
  if (!isFeedbackStoreConfigured()) {
    return (
      <main className="fbadmin-wrap">
        <div className="fbadmin-empty">
          Feedback-Store ist nicht konfiguriert (<code>FEEDBACK_GCS_BUCKET</code> fehlt).
        </div>
      </main>
    );
  }

  const items = await listFeedback();
  return <FeedbackAdminClient items={items} />;
}
