# Gremien- und Sitzungs-Abos

> Lesen vor Arbeit an `abo_gremien*.py`, `gremien_namen.py`, den Endpunkten `/abo-gremium`, `/abo/<id>/gremium`, `/abo/<id>/quittieren`, dem Abmeldelink v2 oder dem Job `ratsmonitor-gremien-abo-lauf`. Gegenstück im Frontend: `frontend/docs/seiten-und-navigation.md` und `frontend/docs/themen-monitoring.md`. **Stand 2026-10-07: live** (Dienst, Frontend, Job + Scheduler, Deadman); Ende-zu-Ende auf Prod abgenommen (Mail, Abmeldelink, Quittieren). Probezeit mit `GREMIEN_ABO_SUPPRESS=1` vom 07. bis 09.10.2026 (15 Läufe, 0 Fehler), seit 09.10. verschickt der Job.

Ein Gremien-Abo beobachtet ein Gremium („Ausschuss für Planen und Stadtentwicklung, Melle"), ein Sitzungs-Abo eine einzelne Sitzung. Beide liegen als `typ: gremium|sitzung` in `abos/abos.json`; der Zustand je Abo liegt in `abos/gremien-stand/<abo_id>.json`. Kein Modell im Weg: was neu ist, ergibt ein Schnappschuss-Diff.

## Module

| Modul | Aufgabe |
|---|---|
| `gremien_namen.py` | Port von `frontend/lib/gremien.ts` (`normalize`, `kandidaten`, `match`). Golden-Fixture `tests/fixtures/gremien-namen.json`, ERZEUGT aus der TS-Fassung. |
| `abo_gremien.py` | Reine Regeln: Schnappschuss, Ereignisse, Fälligkeit, Vermerk je Adresse, Validierung, Empfänger, Abmelden, schlanker Stand. |
| `abo_gremien_stand.py` | Speicher des Zustands (GCS mit CAS bzw. lokal `.abo-daten/gremien-stand/`). |
| `abo_gremien_quelle.py` | Lädt `data/sitzungen-aktuell.json`, `data/explorer-aktuell.json` (Rückfall Voll-Index) und `data/gremien.json` öffentlich; ordnet Sitzungen und Vorlagen einem Abo zu. |
| `abo_gremien_mail.py` | Sammelmail rendern. Versand über `abo_mail.sende`. |
| `abo_gremien_lauf.py` | Der Job. CLI `--takt morgen|stunde`, `--dry-run`, `--nur <id>`, `--an <adresse>`. |

## Regeln und ihre Gründe

1. **Neu heißt: im Index, aber nicht im Zustand.** Die Indexe tragen kein `first_seen`, und ein Delta-Journal in `s3sitzungen`/`s3index` hieße, alle Schreibwege der Pipeline anzufassen. Ereignis-Kennungen: `sitzung:<sid>`, `vorlage:<vid>`, `anlage:<vid>#<label>`, `tops:<sid>#<fp>`, `sitzdok:<sid>#<doktyp>#<doc_id>`. Die `doc_id` kommt aus dem Objektpfad `…/<doktyp>_<doc_id>.pdf`, nie aus der URL (die wechselt mit der Basis-Domain).
2. **Erststand still.** Der Dienst legt beim Anlegen den Zustand mit dem aktuellen Bestand an (create-only); kann er die Quelle nicht laden, steht `erststand: null`, und der Lauf holt den Erststand beim ersten Sehen still nach. Sonst brächte die erste Mail das Protokoll von vor drei Monaten.
3. **Der Zustand wächst additiv.** Ein kurz fehlendes Dokument käme sonst beim Wiederauftauchen erneut. Gestrichen wird nur, was das 120-Tage-Fenster verlassen hat. Zweite Sicherung: `gemeldet` je Ereignis und Adresse.
4. **Auslöser filtern die Meldung, nicht den Zustand.** Wer „Anlagen" später einschaltet, bekommt die Anlagen ab dann.
5. **120 Tage.** Jede Sitzung wird bis 120 Tage nach dem Sitzungstag beobachtet (Protokollauszüge kamen gemessen 6 bis 68 Tage nach dem Protokoll). Ein Sitzungs-Abo endet dann (`abo_gremien.ende`, reine Funktion, kein Statusfeld). „Neue Sitzung" meldet nur Sitzungen ab heute; TOP-Änderungen nur für anstehende Sitzungen. Der TOP-Fingerabdruck läuft über Nummer, Betreff, Öffentlichkeit, Reihenfolge, damit eine nachträgliche Vorlagen-Verknüpfung keine „geänderte Tagesordnung" ist.
6. **Zuordnung nur über die Frontend-Regeln**, bei Mehrdeutigkeit kein Treffer. Ein Abo trägt die Id aus `gremien.json`; eine Sitzung gehört dazu, wenn `match` genau diese Id ergibt. Nur ein Abo ohne Id vergleicht über den normalisierten Namen. Vorlagen: eine Station der Beratungsfolge fällt auf das Gremium (Sitzungs-Abo: am Sitzungstag), oder ein TOP verweist per `vorlage_id` auf sie. Gemessen am 2026-10-07: der Port ordnet 15.789 echte Namen identisch zur TS-Fassung zu.
7. **Fälligkeit misst ab dem letzten Lauf über das Abo** (`letzter_lauf`), nicht ab der letzten Mail: sonst mailte ein wöchentliches Abo beim ersten Fund sofort. Toleranz 12 h gegen Startzeit-Schwankung; ein am Nachmittag angelegtes tägliches Abo ist am nächsten Morgen dran. `--takt stunde` bedient nur `sofort`, `--takt morgen` alle Takte.
8. **Eine Mail je Adresse und Takt.** Dasselbe Ereignis aus Gremien- und Sitzungs-Abo steht einmal (im Gremien-Block); beide Abos vermerken es. Je Sitzung und Art eine Zeile („Protokollauszüge veröffentlicht (46)"). Schwall-Deckel `abo_gremien_mail.DECKEL = 40` **Zeilen**; der Rest steht als „N weitere im Ratsmonitor", gemeldet gilt alles.
   **KI-Kurzzusammenfassungen (seit 2026-10-09):** unter jeder neuen Vorlage ihre Zusammenfassung aus `data/summaries.json`, unter der Sitzungszeile die Vorschau aus der Einladung (`data/sitzungs-summaries.json`), aber nur bei Sitzung, Einladung oder Tagesordnung, nicht beim Protokoll. Etiketten wie in den Themen-Abos (`abo_mail.KI_ETIKETT`, „… der Einladung"), Fußzeilen-Hinweis `abo_gremien_mail.KI_HINWEIS` nur, wenn die Mail KI-Text trägt. Der Lauf erzeugt nichts selbst (kein Modell, keine Kosten); fehlt ein Text oder ist ein Artefakt unlesbar, geht die Meldung ohne ihn raus. Der Text hängt erst beim Rendern an einer Kopie der Meldung (`Quelle.kurzfassung`), nie im Zustand: eine nachgeholte Meldung bringt den dann aktuellen Text.
9. **Vermerk je Adresse erst nach erfolgreichem Versand.** Was an eine Adresse nicht ging, bleibt in `offen` und geht beim nächsten Lauf nur dorthin.
10. **Abmeldelink v2 je Adresse** (`abo_mail.abbestell_token_v2`, Signatur über `v2.`+Nutzlast, derselbe `ABO_TOKEN_SECRET`): trägt die Abos der Mail und die Adresse. Zusatz-Adresse → in diesen Abos `status: abgemeldet` (Besitzerin sieht es bis zum Quittieren); Besitzerin → `aktiv: false`. v1-Tokens bleiben gültig.
11. **Zusatz-Empfänger ohne Bestätigung** (bewusste Entscheidung). Die Bremsen: Format, höchstens 10 je Abo, höchstens 30 neue je Besitzerin und Tag (`abos/empfaenger-kontingent.json`, eigenes Objekt neben `kontingent.json`, weil dessen Aufräumen fremde Zähler verwirft), eine abgemeldete Adresse bleibt für dieses Abo gesperrt, die Besitzerin wird still entfernt.
12. **`abo_lauf.py` überspringt `gremium`/`sitzung`.** Ohne Regel liefen sie dort in den Themen-Zweig.

## Grenzen (bewusst offen)

- Kein Abgleich über Takte hinweg: hat dieselbe Adresse ein Sitzungs-Abo `sofort` und ein Gremien-Abo `taeglich`, kommt dieselbe Tagesordnung stündlich und im Morgen-Digest.
- Gelesen wird das Aktuell-Fenster (sechs Monate nach Freigabedatum). Eine ältere Vorlage, die erst jetzt in die Beratung des Gremiums kommt, sieht der Lauf nicht.
- Der stündliche Lauf startet um :35; ein Scrape, der länger braucht, kommt eine Stunde später an.

## Analytics (seit 2026-10-08)

- **Bestand:** `analytics_rollup.bestand_snapshot` zählt Gremien- und Sitzungs-Abos als eigene Art `gremium` (`gremienAbos`, `nutzerMitGremienAbo`); je Abo stehen `typ`, `gremium_name`, `kommune` (Slug) und als `rhythmus` der `takt`, wo kein Rhythmus steht. PostHog: `abo_bestand.gremien_abos` und `abo_im_bestand` mit `abo_art = gremium`.
- **Versand:** `abo_gremien_lauf._versand_journal` schreibt je echtem Lauf (nicht `--dry-run`, nicht `--an`, nicht bei leerer Quelle) ein Journal-Objekt `versand` mit `quelle: gremien-abo-lauf` (PostHog: `anonym:gremien-abo-lauf`), auch bei null Mails. `mails`, `empfaenger`, `dokumente` (verschiedene gemeldete Meldungen) und dieselben Zahlen als `*_gremium`; gezählt wird nur, was an fremde Adressen ging (`ANALYTICS_AUSSCHLUSS_EMAILS`, Abnahme-Identitäten). Der Lauf schreibt bis zu zwölf Objekte am Tag, Abfragen summieren deshalb; `empfaenger` ist damit eine Summe je Lauf, keine Tages-Vereinigung.
- **Klicks:** jeder Inhaltslink der Mail läuft über `/api/klick` mit der Abo-Art `gremium` im Token (`abo_mail.klick_link`), der Abmeldelink nie. Ein Pseudonym trägt das Token nur für die Besitzerin eines Abos; eine Zusatz-Adresse (oft ein Team-Verteiler) klickt anonym, sonst stünde sie in PostHog als Redakteurin, die sich nie angemeldet hat. Ohne `ANALYTICS_PSEUDONYM_SECRET` am Job bleiben die Direktlinks stehen und es kommt kein einziger Klick an.
- **Feedback-Knopf:** jede Mail trägt unten „Feedback zu dieser Mail geben", über `/api/klick` (`zielart: feedback`); Abzug und Ablauf: `frontend/docs/feedback.md` § Feedback zu einer Abo-Mail. Zusatz-Empfänger ohne Login antworten auf die Mail (Reply-To an die Betreiber-Adresse).
- **Protokoll:** `analytics_posthog` exportiert `gremien_abo_geaendert` (Takt, `ausloeser_an`, Zahl der Zusatz-Empfänger). Die Protokoll-Art `gremien_abo_angelegt` geht nicht mit: das gleichnamige Journal-Ereignis des Frontends ist schon in PostHog.

## Betrieb und Env

- Job `ratsmonitor-gremien-abo-lauf`, Scheduler `…-morgen` (`35 6 * * *`) und `…-stunde` (`35 8-18 * * *`), Europe/Berlin, Args-Override (`roles/run.jobsExecutorWithOverrides` am Job). Setup: `setup_gremien_lauf_job.sh` prüft Pflicht-Env hart.
- Pflicht am Job: `RESEND_API_KEY`, `ABO_TOKEN_SECRET` (derselbe Wert wie am Dienst), `HC_PING_GREMIEN_ABOS`, `ANALYTICS_PSEUDONYM_SECRET` (Klick-Token, seit 2026-10-08), optional `ANALYTICS_AUSSCHLUSS_EMAILS` (Eigen-Traffic im Versand); dazu `ABO_STORE=gcs`, `FEEDBACK_GCS_BUCKET`, `ABO_BASE_URL`, `RATSMONITOR_BASE_URL`.
- **Kill-Switch** `GREMIEN_ABO_SUPPRESS=1` (einziger Chokepoint `abo_gremien_lauf._versende`): nichts geht raus, alles bleibt offen, kein Fehler.
- **Deadman** `HC_PING_GREMIEN_ABOS` (Slug `gremien_abos`), nur Erfolgs-Ping, Leer-Signal und Fehler s. `docs/alarme.md`.
- Am Dienst optional: `ABO_EMPFAENGER_DOMAINS` (kommagetrennt, leer = alle), `ABO_MAX_NEUE_EMPFAENGER_TAG` (Default 30).
- Lokal: `abo_testdaten.py <adresse>` legt je Adresse ein Gremien- und ein Sitzungs-Abo samt Zustand an (echte Indexe); Probelauf-Rezept in `docs/runbook.md`.
