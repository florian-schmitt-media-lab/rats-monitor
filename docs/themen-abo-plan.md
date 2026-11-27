# Themen-Abo — Implementierungsplan

**Stand:** 2026-08-06 · **Status:** Plan, noch nicht begonnen · **Grundlage:** Anforderungs-Interview (2026-08-06)

Redakteure beschreiben im Chat ein Thema („Neubau der Grundschule in Bersenbrück"), sehen sofort,
was es dazu gibt und was ihnen in den letzten 90 Tagen gemeldet worden wäre, abonnieren es und
bekommen künftig automatisch Bescheid, wenn etwas Neues erscheint. Mail zuerst, Google Chat als
zweite Stufe. Abbestellen jederzeit.

Welche Portale ab Werk eingetragen sind, steht in `docs/kommunen.md` §1.

---

> **Stand 2026-08-06, nach dem Prototyp:** Die Kern-Pipeline ist gebaut und am echten
> Bestand gemessen. Was sich gegenüber der ursprünglichen Planung geändert hat und warum,
> steht in Abschnitt 12 — insbesondere: Statusänderungen sind mit dem geplanten Mechanismus
> nicht umsetzbar, und der Ortsbezug musste vom harten Filter zu einem ODER umgebaut werden.

## 0. Getroffene Entscheidungen (Referenz)

| # | Frage | Entscheidung |
|---|---|---|
| 1 | Abo-Repräsentation | Hybrid: LLM-Regel als **großzügiger** Vorfilter + LLM-Urteil je Kandidat mit Begründung |
| 2 | Trigger | **Vorfilter im Scrape-Lauf**, Urteil + Zustellung im **eigenen Cloud-Run-Job** |
| 3 | Auslöser-Scope | Vorlagen (inkl. Anlagen), Protokolle, Tagesordnungen/Einladungen, Statusänderungen |
| 4 | Kanal | Resend-Mail in Phase 1; Google Chat (private Chat-App im Workspace des Verlags) in Phase 2, hinter Notifier-Abstraktion |
| 5 | Identität | E-Mail aus dem bestehenden `rm_user`-Cookie. Google-Login-Umstellung auf die Verlagsdomain bleibt offen (Phase 2) |
| 6 | Abbestellen | Liste im Frontend + signierter Ein-Klick-Link in jeder Nachricht + (Phase 2) Chat-Button |
| 7 | Rhythmus | Pro Abo konfigurierbar: sofort / täglich / wöchentlich |
| 8 | Match-Skalierung | Zweistufig: weite Keywords lokal (kostenlos), dann LLM-Urteil je Kandidat |
| 9 | Urteils-Bündelung | Ein Aufruf je **(Dokument × Nutzer)**, alle betroffenen Abos dieses Nutzers gemeinsam |
| 10 | Vorschau | LLM erzeugt Suchvarianten → Union über `-search` → Kommune-Filter → LLM-Rerank |
| 11 | Rückblick | 90 Tage mit der **echten** Pipeline, asynchron im Job, Deckel 60 Urteile, **keine Zustellung** |
| 12 | Chat-Backend | Zustandslose Runden + Werkzeuge (Tool-Calling), max. 4 Tool-Aufrufe/Runde |
| 13 | UI-Stack | Eigenes CSS wie im Rest der App. **Kein Tailwind, kein shadcn, kein AI-SDK** |
| 14 | Datenmodell | `abos/<sha256(mail)>.json` (Frontend schreibt) + `abo-state/<abo-id>.json` (Job schreibt), privater Bucket |
| 15 | Idempotenz | Zugestellte Dokument-IDs je Abo, Beschneidung nach 180 Tagen |
| 16 | Tracking | Eigener Store, **vollständiges Ereignis-Log** inkl. abgebrochener Entwürfe + Hinweis in der UI |
| 17 | Volltext-Timing | Abo-Kandidaten werden in der Textextraktion **vorgezogen** |
| 18 | Statusänderungen | Fingerabdruck der Beratungsfolge je Vorlage im Index |
| 19 | Nachrichteninhalt | Kurzzusammenfassung + Begründung + Fundstelle + anstehende Beratungstermine |
| 20 | Deckel | Abos/Nutzer, Chat-Runden/Stunde, Urteile/Lauf, Zustellungen/Abo/Tag |
| 21 | Rollout | Beta-Flag `ABO_UI` / `ABO_UI_EMAILS` (Muster wie `THEMEN_UI`) |
| 22 | Doppeltreffer | **Eine** Nachricht, beide Themen genannt, je Thema ein eigener Abbestell-Link |
| 23 | Fehltreffer melden | Im Chat beschreiben (System sucht, Nutzer bestätigt) **oder** Link/Titel nennen |
| 24 | Regel-Regression | Verletzungen anzeigen, Nutzer entscheidet |
| 25 | Löschung | Abo + Zustell-Zustand weg, Urteile anonymisiert als Lernmaterial behalten |
| 26 | Prompts | Im Code (Python-/TS-Konstanten), **kein** GCS-Artefakt |
| 27 | Phase 1 | Kernweg + Tracking + Sitzungsdokumente + Statusänderungen |
| 28 | Phase 2 | Lernen aus Feedback (Regelversionierung, Regressionsprüfung), Google Chat |

**Bewusste Abweichung mit Begründung:** Punkt 27 lässt „Lernen aus Feedback" aus Phase 1 heraus,
Punkt 16 erfasst aber ab Tag 1 alle Urteile und Nutzerreaktionen. Grund: Das Lernmaterial entsteht
nur im laufenden Betrieb und ist nicht rückwirkend erzeugbar. Phase 1 **sammelt**, Phase 2
**verwertet**. Die Datenstrukturen unten sind deshalb bereits vollständig auf Phase 2 ausgelegt.

---

## 1. Verifizierter Ist-Stand (Grundlage der Planung)

Alles nachfolgend Genannte wurde am 2026-08-06 im Code bzw. live in GCS geprüft.

**Pipeline**
- `scrape_incremental.main()` sammelt in `new_records` alle im Lauf neu gespeicherten **Vorlagen**;
  die Liste liegt vollständig bei `scrape_incremental.py:910` vor (`s3index.merge_new`).
- **Lücke:** Die Protokoll-Pässe (`oparl_protokolle_incremental` → `:508`,
  `session_protokolle_incremental` → `:661`) geben nur `(harvested, errors)` zurück. Ihre
  Sitzungsdatensätze gehen ausschließlich an `s3sitz.merge_new` (`:498`, `:657`) und sind für ein
  Abo derzeit **unsichtbar**.
- Laufzeitbudget: typisch ~6 min bei hartem Job-Timeout 900 s. Nach dem Scrape liegen realistisch
  ~300 s an, in denen bereits `ftidx.run(mode="append")` und `build_summaries.run(limit=25)` laufen.
- Textextraktion ist stündlich auf `FULLTEXT_MAX_EXTRACT=80` gedeckelt, Vorlagen und Sitzungen
  werden per `_interleave` gemischt. 208 Dokumente warten aktuell auf OCR.
- Kurzzusammenfassungen entstehen stündlich **nach** dem Volltext-Anbau (`build_summaries`).
- Alarm-Konventionen: zentraler Chokepoint (`_fire_stage_alerts`), `ALERT_SUPPRESS` als
  Kill-Switch, Deadman nur mit Erfolgs-Ping (nie `/fail`), 6 h Grace.

**Index**
- `data/explorer.json`: 3.942 Records, 5,87 MB, genau 13 Felder, ID = `<slug>:<source_id>`,
  global eindeutig. Enthält **nur Vorlagen**. `beratungen[]` = `{gremium, sitzungsdatum, status,
  beschluss, oeffentlich}`.
- `data/sitzungen.json`: 575 KB, Sitzungen mit `dokumente[{doktyp,label,status,freigabedatum,url}]`.
- Text-Sidecars `<slug>/text/<docid>.txt`, public-read, normalisierter Fließtext. 0 Byte = OCR steht aus.
  Die docid-Ableitung existiert in **drei** byte-genauen Ports (Python `build_fulltext_db`,
  `frontend/lib/text-sidecar.ts`, plus das Prompt-Loop-Repo). Änderungen dort immer dreifach nachziehen.

**Suche**
- Cloud-Run-Service `-search`: **nur** `GET /search?q=&limit=`, `GET /warmup`, `GET /health`.
  Keine Filter-Parameter. FTS5 indiziert nur `betreff` + `body`, `bm25(betreff×5, body×1)`.
  `MAX_LIMIT=500`. DB aktuell 159 MiB / 11.826 indizierte Dokumente, Reload-TTL 120 s.
  Service läuft mit 1 GiB RAM und hält die DB im tmpfs — beim Hot-Swap kurzzeitig ~320 MiB Peak.
- **Keine Embeddings, keine semantische Suche, nirgends.**

**Frontend**
- Google-OAuth-Eigenbau, Session-Cookie `rm_user` (HMAC, 30 d), `getUserSession() → {email,name}`.
  Scopes nur `openid email profile`.
- Beta-Flag-Muster: reine Regeln in `lib/themen-flag.ts`, Glue in `lib/themen-access.ts` /
  `lib/prompt-loop-access.ts`. Direkt kopierbar.
- Privater Bucket `example-ratsmonitor-private`, SA `ratsmonitor-feedback` (nur Frontend).
  Prefixe: `feedback/`, `preferences/<sha256(mail)>.json`, `overrides/`, `analytics/daily/`.
- CAS-Schreibmuster (`ifGenerationMatch`, 5 Versuche, 412 → neu lesen) in `lib/summaries-store.ts`.
- LLM-Zugriff: handgeschriebener REST-Client `lib/openai-summary.ts`, **non-streaming**,
  Key-Failover, 120 s Timeout. Kein `ai`, kein `@ai-sdk`, **kein Tailwind**.
- `/statistik` + `/feedback` hinter Passwort-Gate (`proxy.ts`).
- `/api/nutzung` speichert bewusst **keine** Freitexte, IDs, IPs oder Cookies.

**Berechtigungen (relevanter Blocker)**
- Der Pipeline-SA `ratsmonitor-app` hat auf dem privaten Bucket heute nur `objectViewer`.
  Der Abo-Job muss dort **schreiben**.

---

## 2. Architektur im Überblick

```
┌─ FRONTEND (Vercel) ──────────────────────────────────────────────┐
│  /abos                                                            │
│   ├─ Chat-Runden  → POST /api/abo/entwurf   (LLM + Werkzeuge)     │
│   ├─ Vorschau     → Suchvarianten → -search → Rerank              │
│   └─ Abo-Liste    → GET/PUT/DELETE /api/abo                       │
│  /api/abo/unsubscribe?t=<HMAC>   (ohne Login)                     │
│  /statistik → Abschnitt „Themen-Abos"                             │
└───────────────┬───────────────────────────────────────────────────┘
                │ schreibt abos/<sha256(mail)>.json
                │ schreibt abo-events/<datum>.jsonl
         ┌──────▼──────────────── privater Bucket ──────────────────┐
         │  abos/…  abo-state/…  abo-events/…  abo-lernmaterial/…   │
         └──────▲───────────────────────┬──────────────────────────┘
                │ liest Abos            │ schreibt State + Events
┌───────────────┴───────────────────────┴──────────────────────────┐
│  scrape_incremental (stündlich, bestehend)                        │
│   1. Pässe → new_records + NEU: sitz_records                      │
│   2. NEU: abo_prefilter → data/abo-kandidaten.json                │
│   3. ftidx.run(prio=Kandidaten)   ← Volltext vorziehen            │
│   4. build_summaries                                              │
│   5. NEU: Cloud-Run-Job „-abo" auslösen                           │
├───────────────────────────────────────────────────────────────────┤
│  ratsmonitor-abo (NEU, eigener Job, eigene Fehlerdomäne)      │
│   1. Kandidaten + Rückblick-Aufträge laden                        │
│   2. LLM-Urteile, gebündelt je (Dokument × Nutzer)                │
│   3. Zustellung nach Rhythmus, Dedup über gelieferte IDs          │
│   4. Deadman-Ping HC_PING_ABO                                     │
└───────────────────────────────────────────────────────────────────┘
```

**Warum dieser Schnitt:** Der Vorfilter ist reines Python ohne Netzwerk und ohne Kosten, gehört
also dorthin, wo die Datensätze ohnehin im Speicher liegen — und nur dort kann er die
Textextraktion noch beeinflussen. Das Urteil ist der teure, ausfallanfällige Teil und bekommt eine
eigene Fehlerdomäne, damit ein LLM-Ausfall niemals den Scrape-Deadman auslöst.

---

## 3. Datenmodell

### 3.1 Abo-Definitionen — `abos/<sha256(lowercase email)>.json`

Schreiber: **nur Frontend**. Leser: Frontend + Job.

```jsonc
{
  "email": "a.muster@redaktion.example",
  "aktualisiert": "2026-08-06T09:12:44Z",
  "abos": [
    {
      "id": "abo_k3f9x2m1",              // opaque, ^[A-Za-z0-9_-]{1,64}$
      "titel": "Grundschule Bersenbrück",  // vom LLM vorgeschlagen, editierbar
      "satz": "Neubau der Grundschule in Bersenbrück",   // Originalformulierung, unverändert
      "regel_version": 1,
      "regel": {
        "slugs": ["bersenbrueck"],         // leere Liste = alle Kommunen
        "kommunen": ["Stadt Bersenbrück", "Samtgemeinde Bersenbrück"],
        "any_of": [                        // ODER innerhalb, UND zwischen den Gruppen
          ["grundschul", "schulzentrum", "schulgebaeude"],
          ["neubau", "ersatzneubau", "erweiterung", "sanierung", "raumprogramm"]
        ],
        "not": ["kindertagesstaette", "kita"],
        "doktypen": ["vorlage", "anlage", "protokoll", "beschlussuebersicht", "tagesordnung"]
      },
      "regel_historie": [                  // Phase 2 füllt das; Phase 1 legt es nur an
        { "version": 1, "erstellt": "...", "grund": "Erstanlage", "regel": { } }
      ],
      "rhythmus": "sofort",                // sofort | taeglich | woechentlich
      "kanal": { "typ": "mail", "ziel": "a.muster@redaktion.example" },
      "aktiv": true,
      "erstellt": "2026-08-06T09:12:44Z",
      "rueckblick": { "status": "offen", "fenster_tage": 90 }
    }
  ]
}
```

**Warum die Regel so aussieht:** `any_of` ist eine Konjunktion von Disjunktionen — die einzige
Struktur, die ein LLM zuverlässig erzeugt und die ein Mensch noch lesen kann. Sie ist bewusst auf
**Recall** getrimmt: der Vorfilter darf großzügig sein, das Aussieben ist die Aufgabe des Urteils.
Ein Vorfilter, der zu eng ist, kostet nichts — er verliert lautlos Dokumente, und das ist der
Fehler, den bei einem Frühwarn-Werkzeug niemand bemerkt.

**Warum `satz` unverändert bleibt:** Er ist die Wahrheit über die Absicht des Nutzers. Jedes Urteil
argumentiert gegen diesen Satz, nicht gegen die abgeleitete Regel. Die Regel ist nur der Vorfilter.

### 3.2 Zustell-Zustand — `abo-state/<abo-id>.json`

Schreiber: **nur Job**. Damit kein Schreibkonflikt zwischen Frontend und Pipeline entsteht.

```jsonc
{
  "abo_id": "abo_k3f9x2m1",
  "nutzer_hash": "a91f…",                  // sha256(mail), kein Klartext im State
  "geliefert": { "bersenbrueck:1822": "2026-08-06T10:02:00Z" },   // Beschneidung nach 180 d
  "beratungen_fp": { "bersenbrueck:1822": "7c1a…" },              // für Statusänderungen
  "urteile": [
    { "doc_id": "bersenbrueck:1822", "urteil": true, "konfidenz": 0.86,
      "begruendung": "…", "modell": "gpt-5.4-mini", "ts": "…",
      "nutzer_korrektur": null }           // Phase 2: true|false
  ],
  "zustellungen_heute": { "datum": "2026-08-06", "anzahl": 3 },
  "letzter_lauf": "2026-08-06T10:02:00Z",
  "rueckblick": { "status": "fertig", "geprueft": 47, "treffer": 11, "ts": "…" }
}
```

### 3.3 Ereignis-Log — `abo-events/<YYYY-MM-DD>.jsonl`

Schreiber: Frontend (Chat-Runden) **und** Job (Urteile, Zustellungen). Append-only, ein Objekt pro
Tag, JSON-Lines. Kein CAS nötig, wenn pro Schreiber eine eigene Datei genutzt wird:
`abo-events/<datum>-web.jsonl` und `abo-events/<datum>-job.jsonl`. Das vermeidet die
Read-Merge-Write-Kollision zwischen zwei unabhängigen Schreibern vollständig.

```jsonc
{"ts":"…","typ":"chat_runde","nutzer_hash":"a91f…","runde":2,
 "eingabe":"auch die Samtgemeinde","entwurf_version":2,
 "tools":["suche","zaehle"],"vorschau_treffer":14,"dauer_ms":3120}
{"ts":"…","typ":"entwurf_verworfen","nutzer_hash":"a91f…","runden":3,"letzter_titel":"…"}
{"ts":"…","typ":"abo_angelegt","nutzer_hash":"a91f…","abo_id":"…","satz":"…","regel":{ }}
{"ts":"…","typ":"urteil","abo_id":"…","doc_id":"…","urteil":true,"konfidenz":0.86,"tokens":12480}
{"ts":"…","typ":"zustellung","abo_id":"…","kanal":"mail","dokumente":2}
{"ts":"…","typ":"abbestellt","abo_id":"…","weg":"link","lebensdauer_tage":34}
```

**Der wertvollste Datensatz sind `entwurf_verworfen`-Ereignisse.** Ein Nutzer, der drei Runden lang
formuliert und dann abbricht, sagt mehr über die Schwächen des Systems aus als zehn erfolgreiche
Anlagen. Deshalb wird jede Runde protokolliert, nicht nur der Abschluss.

### 3.4 Lernmaterial — `abo-lernmaterial/goldset.jsonl`

Beim Löschen eines Abos wandern dessen Urteile hierhin, **ohne** `nutzer_hash` und ohne `abo_id`:
`{satz, doc_id, urteil, nutzer_korrektur, ts}`. Das ist die Grundlage der Regressionsprüfung in
Phase 2 und der einzige Datenbestand, der eine Kontolöschung überlebt.

### 3.5 Kandidaten-Übergabe — `data/abo-kandidaten.json` (öffentlicher Bucket)

Vom Scrape geschrieben, vom Job gelesen. Enthält **keine** personenbezogenen Daten, nur
Dokument-IDs und die Abo-IDs, die der Vorfilter getroffen hat — deshalb unkritisch im
Daten-Bucket und ohne zusätzliche Berechtigungen lesbar.

```jsonc
{ "lauf": "2026-08-06T10:00:00Z",
  "kandidaten": [
    { "doc_id": "bersenbrueck:1822", "typ": "vorlage",
      "text_keys": ["bersenbrueck/text/1822__00_vorlage", "…__01_Anlage"],
      "abos": ["abo_k3f9x2m1", "abo_p2n8"], "volltext_bereit": false }
  ] }
```

---

## 4. Umsetzung Pipeline (Python)

### 4.1 Neue Module

| Datei | Inhalt | Rein/testbar |
|---|---|---|
| `abo_regel.py` | Auswertung der Vorfilter-Regel gegen einen Datensatz. Normalisierung (Kleinschreibung, Umlaut-Faltung, Wortstamm-Präfixe), `any_of`/`not`/`slugs`/`doktypen`. | **ja, vollständig rein** |
| `abo_store.py` | GCS-Zugriff: Abos lesen, State lesen/schreiben (CAS), Events anhängen, Lernmaterial. | Anbindung, dünn |
| `abo_prompts.py` | Prompt-Konstanten: Regel-Erzeugung, Urteil, Rerank. Versionsnummer als Konstante. | rein |
| `abo_urteil.py` | Baut den Urteils-Prompt je (Dokument × Nutzer), ruft `openai_client`, validiert die Antwort gegen ein JSON-Schema. | Prompt-Bau + Antwort-Parsing rein |
| `abo_zustellung.py` | Fälligkeit nach Rhythmus, Bündelung je Nutzer, Deckel, Rendering (HTML + Text), Notifier-Interface. | Fälligkeit/Bündelung/Deckel **rein** |
| `abo_kanal.py` | `MailKanal` (Resend, wiederverwendet `notify_captcha._send`). Phase 2: `ChatKanal`. | Anbindung |
| `run_abos.py` | Job-Einstiegspunkt, Reihenfolge, Deckel, Deadman-Ping, Kill-Switch-Chokepoint. | Ablauf |

### 4.2 Änderungen an bestehenden Modulen

**`scrape_incremental.py`**
1. `oparl_protokolle_incremental` (`:508`) und `session_protokolle_incremental` (`:661`) geben ein
   drittes Tupel-Element `sitz_records` zurück. `_run_passes` (`:213-245`) verarbeitet bereits
   2er- **und** 3er-Tupel — die Struktur trägt das ohne Umbau.
2. Neuer Aufruf nach `s3index.merge_new` (`:910`):
   ```python
   kandidaten = abo_prefilter.run(new_records, sitz_records, abo_store.load_all_abos())
   ```
   Reines Python, keine Netzwerkaufrufe außer dem einmaligen Laden der Abos. Eigene `try/except`,
   ein Fehler hier darf den Lauf nie kippen.
3. `ftidx.run(mode="append", prio_keys=[…])` — die Text-Keys der Kandidaten werden vorgezogen.
4. Nach `build_summaries`: Auslösen des Abo-Jobs per Cloud Run Admin API
   (`run.googleapis.com/v2/…/jobs/ratsmonitor-abo:run`), fire-and-forget, eigene Fehlerdomäne.
   Der Pipeline-SA braucht dafür `roles/run.invoker` auf dem neuen Job.

**`build_fulltext_db.py`**
- `_interleave` (`:111-124`) bekommt eine dritte Quelle: die Prio-Kandidaten laufen **vor** der
  regulären Mischung, zählen aber gegen einen **eigenen** Deckel `FULLTEXT_PRIO_EXTRACT=20`
  zusätzlich zu den bestehenden 80. Grund: der 80er-Deckel schützt das Laufzeitbudget; ihn für
  Abos zu verbrauchen würde die normale Volltext-Abdeckung verlangsamen und damit ausgerechnet
  die Suche schwächen, aus der die Abos gespeist werden.

**`s3index.py`**
- `to_index_record` (`:57-83`) ergänzt `beratungen_fp` = stabiler Hash über die sortierte
  Beratungsfolge (`gremium|sitzungsdatum|status|beschluss`). Neues 14. Feld in `INDEX_FIELDS`.
- **Wichtig:** Der erste Lauf nach dem Deploy schreibt den Fingerabdruck für alle 3.942 Records.
  Der Statusänderungs-Vergleich muss deshalb einen fehlenden Vorgänger-Wert als „kein Vergleich
  möglich" behandeln, nicht als Änderung — sonst meldet der erste Lauf alles.

### 4.3 Ablauf des Abo-Jobs (`run_abos.py`)

```
 1. Kill-Switch: ABO_SUPPRESS=1 → nichts zustellen (aber weiter urteilen und protokollieren)
 2. abo-kandidaten.json laden (leer/fehlt → sauberer Leerlauf, Ping, Ende)
 3. Nachhol-Fenster: zusätzlich alle Kandidaten der letzten 7 Tage, deren Volltext
    inzwischen verfügbar ist und die noch kein Urteil haben
 4. Rückblick-Aufträge einsammeln (Status "offen")
 5. Gruppieren zu (Dokument × Nutzer)
 6. Je Gruppe ein LLM-Urteil; harter Deckel URTEILE_MAX=200 pro Lauf
    → Überschreitung: Rest bleibt offen, Mail an den Betreiber, Deadman-Ping bleibt aus
 7. Urteile in abo-state schreiben (CAS), Ereignisse protokollieren
 8. Statusänderungen: beratungen_fp der gelieferten Dokumente vergleichen
 9. Zustellung: je Nutzer bündeln, Rhythmus prüfen, Tagesdeckel prüfen, senden
10. Gelieferte IDs eintragen; Beschneidung > 180 Tage
11. hc.ping_success("abo") — nur wenn kein Schritt hart gescheitert ist
```

**Schritt 9 im Detail (Doppeltreffer-Auflösung):** Trifft ein Dokument mehrere Abos desselben
Nutzers mit unterschiedlichem Rhythmus, gewinnt der **schnellste** Rhythmus; die übrigen Abos
tragen das Dokument still als geliefert ein. Die Nachricht nennt alle betroffenen Themen und
enthält je Thema einen eigenen Abbestell-Link. Ohne diese Regel bekäme ein Nutzer dasselbe
Dokument zweimal — einmal sofort und einmal im Tagesdigest.

### 4.4 Der Urteils-Prompt

Ein Aufruf, ein Dokument, alle betroffenen Abos **eines** Nutzers:

```
System: Du entscheidest, ob ein kommunalpolitisches Dokument zu den Themen
        eines Lokalredakteurs passt. Streng: nur echte Sachbezüge, keine
        bloßen Wortübereinstimmungen. Antworte im vorgegebenen JSON-Schema.

User:   DOKUMENT
        Kommune: Stadt Bersenbrück | Art: Beschlussvorlage
        Betreff: Ersatzneubau der Grundschule; hier: Raumprogramm
        Beratungsfolge: Ausschuss für Bauen und Umwelt, 17.08.2026 (Vorberatung)
        Volltext (gekürzt auf 30.000 Zeichen): …

        THEMEN
        [1] "Neubau der Grundschule in Bersenbrück"
            Frühere Korrekturen: ✗ Kita-Neubau Rieste (unpassend)   ← Phase 2
        [2] "Windkraft in der Samtgemeinde Neuenkirchen"

Antwort: {"urteile":[{"thema":1,"passt":true,"konfidenz":0.9,
                      "begruendung":"Behandelt das Raumprogramm des Ersatzneubaus…",
                      "fundstelle":"Raumprogramm für den Ersatzneubau der Grundschule"},
                     {"thema":2,"passt":false,"konfidenz":0.95,"begruendung":"…"}]}
```

Volltext auf 30.000 Zeichen gekappt (`openai_entities` nutzt 40.000; hier knapper, weil die
Themenliste zusätzlich Platz braucht). `reasoning_effort: low`, Modell `gpt-5.4-mini` wie im Rest
des Projekts, Structured Outputs mit striktem Schema, Key-Failover über `openai_client`.

---

## 5. Umsetzung Frontend (Next.js)

### 5.1 Neue Dateien

| Datei | Inhalt |
|---|---|
| `lib/abo-model.ts` | Typen + **reine** Regeln: `isValidAboId`, `normalizeRegel`, `matchesVorfilter` (TS-Spiegel von `abo_regel.py`), `aboLimitReached`, `unsubscribeToken`/`verifyUnsubscribeToken` (HMAC) |
| `lib/abo-store.ts` | Lesen/Schreiben `abos/<hash>.json` im privaten Bucket, CAS nach dem Muster aus `summaries-store.ts` |
| `lib/abo-access.ts` | Beta-Gate, wiederverwendet `themenUiGloballyOpen`/`emailOnBetaAllowlist` aus `lib/themen-flag.ts` (keine Kopie) |
| `lib/abo-vorschau.ts` | Suchvarianten → `-search` (serverseitig) → Union/Dedup → Kommune-Filter → LLM-Rerank |
| `lib/abo-events.ts` | Anhängen an `abo-events/<datum>-web.jsonl` |
| `lib/abo-chat.ts` | Runden-Logik, Werkzeug-Definitionen, Aufruf-Schleife (max. 4 Werkzeugaufrufe) |
| `app/abos/page.tsx` | Server-Component: Gate prüfen, Abos laden |
| `app/abos/abos-client.tsx` | Chat-Eingabe, Entwurfskarte, Vorschau-Liste, Abo-Liste mit Pause/Löschen |
| `app/api/abo/entwurf/route.ts` | Chat-Runde: Session → Ratelimit → LLM mit Werkzeugen → Entwurf + Vorschau |
| `app/api/abo/route.ts` | GET/POST/PUT/DELETE der Abos |
| `app/api/abo/unsubscribe/route.ts` | Signierter Link, **ohne** Login, GET zeigt Bestätigung, POST führt aus |
| `app/statistik/…` | Abschnitt „Themen-Abos" |

### 5.2 Die Werkzeuge des Chat-Modells

Drei, mehr nicht. Jedes ist serverseitig implementiert, das Modell bekommt nie eine URL in die Hand.

| Werkzeug | Parameter | Zweck |
|---|---|---|
| `suche` | `begriff`, `slugs?` | Volltextsuche über `-search`, liefert die Top-10 gekürzt zurück |
| `zaehle` | `regel` | Wie viele Dokumente der letzten 90 Tage fängt dieser Vorfilter? Rein lokal gegen `explorer.json` + `sitzungen.json` |
| `kommunen` | `text` | Löst „Bersenbrück", „die Samtgemeinde Fürstenau", „Landkreis" auf echte Slugs auf (Samtgemeinde-Split beachten) |

`zaehle` ist das wichtigste: es lässt das Modell erkennen, ob eine Regel ins Leere läuft oder alles
einsammelt, **bevor** der Nutzer abonniert. Genau das ist der Unterschied zwischen einem Abo, das
trifft, und einem, das enttäuscht.

### 5.3 Vorschau versus Rückblick

Beide werden getrennt beschriftet, weil sie verschiedene Fragen beantworten:

- **„Das gibt es dazu bisher"** (sofort, im Chat): Recherche über Suchvarianten und Rerank. Zeigt,
  ob das Thema im Bestand überhaupt existiert. Kosten: 1 LLM-Aufruf für die Varianten,
  1 für den Rerank, plus 5-8 Suchanfragen.
- **„Das hättest du in 90 Tagen bekommen"** (asynchron, nach dem Anlegen): echter Vorfilter,
  echtes Urteilsmodell, Deckel 60 Urteile nach Retrieval-Rang. **Wird nie zugestellt**, nur
  angezeigt — sonst wäre die erste Mail eines frischen Abos ein Schwall aus dem letzten Vierteljahr.
  Ergebnis erscheint beim Abo, sobald der nächste Job-Lauf durch ist (max. 1 h).

### 5.4 Sichtbarer Hinweis (Pflicht wegen Tracking)

Über dem Chat-Feld, unaufdringlich aber nicht versteckt:

> Deine Themeneingaben werden gespeichert, damit wir die Trefferqualität verbessern können.
> Sie sind nur für das Ratsmonitor-Team einsehbar.

Ohne diesen Hinweis wäre das Ereignis-Log eine stille Änderung der Zusage, die `/api/nutzung`
heute macht. Der Hinweis ist billig, das Vertrauen der Redaktion ist es nicht.

---

## 6. Infrastruktur

### 6.1 Neuer Cloud-Run-Job

```
Name        ratsmonitor-abo
Region      europe-west3
Image       geteilt mit -incremental (Achtung: nach Code-Änderung BEIDE deployen)
Command     python run_abos.py
Speicher    1 GiB, Timeout 900 s, max-retries 1
SA          ratsmonitor-app
ENV         OPENAI_API_KEY, OPENAI_API_KEY_BACKUP, RESEND_API_KEY,
            ABO_GCS_BUCKET, HC_PING_ABO, ABO_UNSUB_SECRET,
            URTEILE_MAX=200, ABO_SUPPRESS (anfangs 1)
Trigger     vom -incremental-Lauf ausgelöst (kein eigener Scheduler)
```

Zusätzlich ein **Sicherheitsnetz-Scheduler** `0 8-18 * * *` um :40, der den Job auch dann startet,
wenn der Scrape-Lauf ihn nicht ausgelöst hat (etwa weil er selbst gescheitert ist). Der Job ist
idempotent, ein Doppelstart schadet nicht — die gelieferten IDs verhindern Doppelzustellung.

### 6.2 Berechtigungen (Blocker, zuerst erledigen)

Der Job-SA braucht Schreibrechte auf dem privaten Bucket, aber **nicht** auf `feedback/` (PII).
Zwei Wege:

1. **Bedingte IAM-Bindung** (empfohlen): `roles/storage.objectAdmin` für
   `ratsmonitor-app` mit Bedingung
   `resource.name.startsWith("projects/_/buckets/<bucket>/objects/abo-")`.
   Deckt `abo-state/`, `abo-events/`, `abo-lernmaterial/` ab, lässt `feedback/` und
   `preferences/` unangetastet.
2. Eigener Bucket `example-ratsmonitor-abos`. Gröber getrennt, aber trivial zu verstehen.

Weg 1 hält die Zahl der Buckets klein und ist präziser; er muss allerdings beim Anlegen neuer
Prefixe mitgedacht werden. Falls die Bedingung im Betrieb Reibung erzeugt, ist Weg 2 der
Rückfallplan.

Zusätzlich: `roles/run.invoker` für `ratsmonitor-app` auf dem neuen Job.

### 6.3 Deadman

Neuer Check in der healthchecks-Instanz des Projekts,
Slug `ratsmonitor-abo`, Zeitplan `0 8-18 * * *`, Grace 6 h, **nur Erfolgs-Ping, kein `/fail`**
(Projektkonvention). Gesund heißt: Lauf durchgelaufen, kein harter Fehler, Urteilsdeckel nicht
gerissen. Ein einzelner gescheiterter LLM-Aufruf alarmiert bewusst nicht.

### 6.4 Env-Vars Frontend (Vercel)

`ABO_UI`, `ABO_UI_EMAILS`, `ABO_UNSUB_SECRET` (eigenes Secret, **nicht** `USER_SESSION_SECRET`
wiederverwenden — der Abbestell-Link geht per Mail raus und hat eine andere Lebensdauer als eine
Sitzung), `ABO_GCS_BUCKET`. `OPENAI_API_KEY`, `FEEDBACK_GCP_SA_KEY` etc. sind bereits gesetzt.

---

## 7. Deckel und Grenzen

| Grenze | Wert | Verhalten bei Überschreitung |
|---|---|---|
| Aktive Abos je Nutzer | 10 | Anlegen blockiert, Hinweis „zuerst ein Thema entfernen" |
| Chat-Runden je Nutzer und Stunde | 20 | 429, Muster aus `lib/regenerate-rate-limit.ts` |
| Werkzeugaufrufe je Runde | 4 | Schleife bricht ab, Modell antwortet mit dem, was es hat |
| Urteile je Job-Lauf | 200 | Rest bleibt offen, Betreiber-Mail, kein Deadman-Ping |
| Urteile je Rückblick | 60 | Ausweis „weitere Kandidaten nicht geprüft" |
| Zustellungen je Abo und Tag | 10 | Bündelung: „37 weitere Dokumente, im Explorer ansehen" |
| Volltext je Dokument | 30.000 Zeichen | Kappung |
| Gelieferte IDs | 180 Tage | Beschneidung beim Schreiben |

**Kostenschätzung** (gpt-5.4-mini, $0,75/1M Eingabe, $4,50/1M Ausgabe):
- Laufender Betrieb bei 10 Nutzern / 30 Abos: geschätzt 15-25 Urteile pro Tag à ~13k Token
  → rund **6-10 €/Monat**.
- Je neu angelegtem Abo: Rückblick bis 60 Urteile → einmalig rund **0,50 €**.
- Chat-Runden: vernachlässigbar (kurze Prompts), dominiert von den Werkzeug-Suchen (kostenlos).

---

## 8. Fehlermodelle

| Fehler | Wirkung | Absicherung |
|---|---|---|
| LLM komplett aus | Keine Urteile, keine Zustellung | Eigene Fehlerdomäne, Deadman schlägt nach 6 h an. Kandidaten bleiben offen und werden im Nachhol-Fenster erneut geprüft |
| Job-Lauf fällt aus | Nichts geht raus | 7-Tage-Nachhol-Fenster heilt still; Sicherheitsnetz-Scheduler startet unabhängig vom Scrape |
| Job läuft doppelt | Doppelte Mails | Gelieferte IDs werden **vor** dem Senden geprüft und **nach** erfolgreichem Senden geschrieben. Bei Absturz zwischen Senden und Schreiben ist eine Doppelmail möglich — bewusst akzeptiert, weil die Gegenrichtung (vorher schreiben) stille Verluste erzeugt, und ein verlorenes Dokument wiegt bei einem Frühwarn-Werkzeug schwerer als ein doppeltes |
| Volltext fehlt (OCR steht aus) | Urteil nur auf Metadaten | Dokument bleibt bis zu 7 Tage in der Nachhol-Liste; erscheint der Text, wird erneut geurteilt. Bereits gemeldete Dokumente melden nicht erneut |
| Vorfilter zu eng | Stiller Verlust | Der Rückblick deckt genau das auf, **bevor** der Nutzer sich darauf verlässt. Zusätzlich meldet `zaehle` im Chat einen Vorfilter mit 0 Treffern |
| Vorfilter zu weit | Urteilskosten explodieren | Urteilsdeckel je Lauf, Betreiber-Mail. `zaehle` warnt schon im Chat bei mehr als 200 Treffern |
| Abo-Datei beschädigt | Nutzer verliert alle Abos | CAS-Muster: `JSON.parse` **ohne** try/catch, damit eine defekte Datei niemals überschrieben wird (Regel aus `summaries-store.ts`) |
| Frontend und Job schreiben gleichzeitig | Datenverlust | Strikte Trennung: Frontend schreibt nur `abos/`, Job nur `abo-state/`. Getrennte Ereignis-Dateien je Schreiber |
| Erster Lauf nach Fingerabdruck-Deploy | Alles sieht „geändert" aus | Fehlender Vorgängerwert = kein Vergleich, keine Meldung |
| Backfill überlappt | Massen-Zustellung | `ABO_SUPPRESS=1` als Kill-Switch am **einen** Chokepoint in `abo_zustellung.deliver()` — die Lehre aus dem Protokoll-Alarm, wo der Schalter pro Pfad gebaut war und drei Pfade weitergemailt haben |

---

## 9. Testplan (TDD, Pflicht laut Projektkonvention)

**Reine Python-Tests** (kein Netz, keine GCS, kein LLM):
- `test_abo_regel.py` — Normalisierung (Umlaute, Kompositа, Groß/Klein), `any_of`-Konjunktion,
  `not`-Ausschluss, Slug-Filter, Doktyp-Filter, leere Regel fängt nichts statt alles
- `test_abo_zustellung.py` — Rhythmus-Fälligkeit über Tages- und Wochengrenzen, Bündelung je
  Nutzer, Doppeltreffer-Auflösung (schnellster Rhythmus gewinnt), Tagesdeckel, Dedup über
  gelieferte IDs, 180-Tage-Beschneidung
- `test_abo_urteil.py` — Prompt-Bau bei mehreren Themen, Antwort-Parsing, Verhalten bei
  fehlerhaftem JSON, Volltext-Kappung
- `test_abo_fingerprint.py` — Beratungsfolge-Hash stabil bei Reihenfolgewechsel, fehlender
  Vorgänger meldet nicht, echte Statusänderung meldet
- `test_abo_suppress.py` — Kill-Switch greift für **alle** Kanäle am Chokepoint
- `test_incremental_abo_prefilter.py` — Vorfilter-Fehler kippt den Scrape-Lauf nicht

**Frontend-Tests (Vitest):**
- `abo-model.test.ts` — ID-Validierung, Abo-Limit, Abbestell-Token (Signatur, Manipulation,
  Ablauf), `matchesVorfilter` **gegen dieselben Fixtures wie der Python-Test** (die beiden
  Implementierungen müssen identisch entscheiden, sonst zeigt die Vorschau etwas anderes als der Job)
- `abo-vorschau.test.ts` — Union/Dedup über Varianten, Kommune-Filter, Rangordnung
- `abo-chat.test.ts` — Werkzeug-Schleife bricht bei 4 Aufrufen ab, Entwurf-Fortschreibung über Runden

**Manuelle Abnahme** (im Browser):
Thema eingeben → Vorschau prüfen → nachschärfen → abonnieren → Rückblick abwarten →
Testdokument einspielen → Mail prüfen → Abbestell-Link klicken → Abo ist weg.

---

## 10. Reihenfolge der Umsetzung

**Paket A — Fundament (ohne UI, ohne Zustellung)**
1. IAM-Bedingung für den Job-SA setzen (Blocker für alles Weitere)
2. `abo_regel.py` + Tests
3. `abo_store.py`, Datenstrukturen anlegen, Fixture-Abo von Hand ins GCS legen
4. `abo_prefilter` in `scrape_incremental` einhängen, Kandidatendatei entsteht
5. `sitz_records` aus den Protokoll-Pässen durchreichen
6. `beratungen_fp` in `s3index`

**Paket B — Urteil und Zustellung (`ABO_SUPPRESS=1`)**
7. `abo_urteil.py` + `abo_prompts.py` + Tests
8. `run_abos.py`, Job anlegen, Deadman einrichten
9. `abo_zustellung.py` (Rendering, Bündelung, Deckel) + Tests
10. Mehrere Tage mitlaufen lassen und die Ereignisse auswerten: **Was wäre gemeldet worden?**
    Erst wenn das überzeugt, `ABO_SUPPRESS` entfernen

**Paket C — Frontend**
11. Beta-Gate + `/abos`-Seite + Abo-Liste (Lesen, Pausieren, Löschen)
12. `/api/abo/entwurf` mit Werkzeugen, Chat-UI in eigenem CSS
13. Vorschau (Suchvarianten, Union, Rerank)
14. Abbestell-Route mit signiertem Link
15. Rückblick-Auftrag + Anzeige des Ergebnisses

**Paket D — Tracking**
16. Ereignis-Log in Frontend und Job, Hinweis in der UI
17. `/statistik`-Abschnitt: Themen, Abbruchquote, Trefferquote je Abo, Urteilskosten

**Paket E — Pilot**
18. Freigabe für dich und ein bis zwei Redakteure, `ABO_SUPPRESS` aus
19. Zwei Wochen beobachten, Ereignis-Log auswerten, Vorfilter-Heuristik nachziehen

**Phase 2 (separater Plan):** Lernen aus Feedback (Regelversionierung, Regressionsprüfung gegen
das Goldset, „passte nicht"/„fehlte" im Chat), Google-Chat-App im Workspace des Verlags, Abo-Vorschläge
aus dem Ereignis-Log.

---

## 11. Offene Punkte für Phase 2

- **Google-Chat-App:** Setzt ein GCP-Projekt in der Organisation des Verlags oder eine dortige
  Veröffentlichung als private App voraus. Abstimmung mit dessen IT ist ein eigener Vorgang und
  sollte parallel zu Paket C angestoßen werden, weil die Vorlaufzeit von außen bestimmt wird.
  Vorbereitung in Phase 1: `kanal` ist bereits ein Objekt mit `typ`, `abo_kanal.py` hat ein
  Interface. Der Wechsel ist dann ein neuer Kanal, keine Migration.
- **Google-Login auf der Verlagsdomain:** Erst relevant, wenn die Chat-App kommt. Vorher kein Nutzen.
- **`explorer.json`-Skalierungswand:** Der Vorfilter im Scrape lädt heute alle Abos, nicht den
  Index — er ist von der Wand nicht betroffen. Das `zaehle`-Werkzeug im Frontend liest allerdings
  `explorer.json` (5,87 MB). Beim 12-Jahres-Archiv muss es serverseitig auf einen Zählindex
  umgestellt werden.
- **Entitäten-Register:** Es ist eingefroren (nur ein Teil der Kommunen) und wird
  hier bewusst **nicht** genutzt. Sollte es wiederbelebt und stündlich fortgeschrieben werden,
  wäre es ein natürlicher zusätzlicher Vorfilter-Kanal („alle Dokumente zu Entität X").

---

## 12. Was der Prototyp ergeben hat (2026-08-06)

Die Kette ist gebaut (`abo_regel`, `abo_korpus`, `abo_thema`, `abo_prompts`,
`abo_kandidaten`, `abo_ranking`, `abo_urteil`, `abo_zustellung`, `abo_mail`, `llm`,
`simulate_abo`, `abo_service`) und gegen den echten Bestand gemessen. Grundlage der
Messung ist ein Goldstandard aus 8 realistischen Redaktionsthemen mit 141 belegten
Treffern, 24 Grenzfällen und 56 Verwechslungen (Dokumente, die ein naiver Keyword-Filter
fängt, die aber nicht zum Thema gehören).

### 12.1 Ergebnisse

| Stufe | Ergebnis |
|---|---|
| Kandidatengewinnung | **140/141 (99,3 %)** |
| Relevanz-Ranking | alle Treffer der 6 eng umrissenen Themen in den Top 20; 128/141 (90,8 %) bei Deckel 60 |
| LLM-Urteil, echte Treffer | **42/43 (97,7 %)** erkannt |
| LLM-Urteil, Verwechslungen | **44/47 (93,6 %)** abgewehrt |

Die verbliebenen Fehler sind Grenzfälle, keine Aussetzer: das Freibad **Bippen** in
derselben Samtgemeinde wie das gesuchte Freibad Fürstenau, und der Ganztagsanspruch an
einer **Förderschule** statt an Grundschulen. Beides ist verteidigbar und genau das
Material, aus dem in Phase 2 das Nutzer-Feedback lernt.

### 12.2 Drei Korrekturen, die die Messung erzwungen hat

**Der Ortsbezug darf nicht hart filtern (Entscheidung 1 geändert).** Ein Portal-Filter,
wie ihn das Modell vorschlägt, kostete 13 der 141 Treffer. Nicht zufällig: Bei
"Feuerwehrhaus Herringhausen" tippte das Modell auf das Portal Bramsche, die Dokumente
liegen in Bohmte (Herringhausen ist ein Ortsteil, und den gibt es mehrfach) — 0 von 6.
Bei einer Grundschule in einer Mitgliedsgemeinde liegen die meisten Vorlagen im Portal
der **Samtgemeinde**, weil die Schulträgerin ist. Kein Modell errät diese
Zuständigkeit verlässlich, und ein Redakteur sollte sie nicht kennen müssen. Jetzt gilt:
Portal **oder** Ortsname im Text, geprüft erst mit Volltext (`abo_regel.ortsbezug_ok`).
Das hob den Recall von 90,8 % auf 99,3 %.

**Die Kandidatur muss über den Volltext laufen, nicht über Metadaten.** Eine Kandidatur
über Betreff und Kommune fand für ein Windkraft-Thema einer Samtgemeinde **null** Dokumente, der
Volltext-Index liefert 18. Das Thema steht im Dokumenttext, nicht in der Betreffzeile.
`abo_kandidaten` vereinigt deshalb Volltextsuche und Metadaten-Vorfilter.

**Ohne Relevanz-Ranking ist die zweite Stufe schädlich.** Breite Themen erzeugen mehrere
hundert Kandidaten (Ganztagsanspruch: 752 für 53 echte Treffer). Alle zu beurteilen
kostet nicht nur, es schadet: Bei 750 Urteilen erzeugt selbst eine Fehlerquote von 3 %
rund 20 Fehltreffer. `abo_ranking` sortiert deterministisch nach Betrefftreffern,
Ortsnamen im Betreff, Termdichte im Volltext und Erfüllung der vollen Regel.

### 12.3 Statusänderungen: nicht umsetzbar wie geplant (Entscheidung 18 zurückgenommen)

Der geplante Fingerabdruck der Beratungsfolge im Index kann strukturell nicht funktionieren:
Der stündliche Lauf holt die Beratungsfolge einer **bereits erfassten** Vorlage nie erneut
(alle Vorlagen-Pässe filtern auf `missing`, z.B. `scrape_incremental.py:371`), und der
nächtliche Repair ist additiv. `repair_beratung_status.py:10-14` sagt es wörtlich. Der
Fingerabdruck würde beim Ersterfassen einfrieren und nie wieder feuern.

Statusänderungen brauchen einen **eigenen Re-Scrape-Pass** je RIS-Adapter mit eigenem
Laufzeitdeckel. Das ist ein eigenes Paket und gehört nicht in die erste Ausbaustufe.
Als Zwischenlösung liefert die Zustellmail bereits die **anstehenden** Beratungstermine
aus der Beratungsfolge ("steht am 17.08. im Bauausschuss") — journalistisch oft
wertvoller als die Nachricht, dass gestern etwas beschlossen wurde.

### 12.4 Weitere Befunde aus dem Gegenlesen

- **Sitzungsdokumente** (Protokolle, Tagesordnungen) haben als Metadaten-Textsignal nur
  den Gremiumsnamen. Ihr Vorfilter muss zwingend auf dem Volltext laufen — über die
  Volltext-Kandidatur ist das gelöst.
- **`sitz_records` dürfen nicht als drittes Tupel-Element** aus den Protokoll-Pässen
  zurückgegeben werden: `_run_passes` kippt sie in dieselbe Liste, die an
  `s3index.merge_new` geht, und sie landeten als kaputte Pseudo-Vorlagen in
  `explorer.json`. Es braucht einen eigenen Rückkanal.
- **GCS kann nicht anhängen.** "Append-only JSONL" für das Ereignis-Log bedeutet
  Read-Modify-Write; bei parallelen Vercel-Invocations gehen Events verloren. Ein Objekt
  pro Ereignis ist der einfachere Weg.
- **Die Kandidatendatei gehört in den privaten Bucket**, nicht in den öffentlichen: Die
  Zuordnung Dokument → Abo-ID macht öffentlich sichtbar, welche Themen die Redaktion
  beobachtet.

### 12.5 Modellwahl und gemessene Kosten (2026-08-06)

**Abgelöst durch §12.6** (seit 2026-09-24 laufen Regel und Urteil auf `gpt-6-luna`).
Der Abschnitt bleibt als Begründung der damaligen Wahl stehen.

Gemessen mit echten API-Aufrufen gegen den Goldstandard, 90 Urteile je Modell
(43 echte Treffer, 47 Verwechslungen). Preise laut
`developers.openai.com/api/docs/pricing`, abgerufen am 2026-08-06.

| Modell | Treffer erkannt | Verwechslungen abgewehrt | Ø Tokens | Kosten je Urteil |
|---|---|---|---|---|
| `gpt-5.4-nano` | 42/43 | 43/47 | 3.637 in / 146 out | **$0,00091** |
| `gpt-5.4-mini` | 42/43 | 45/47 | 3.637 in / 136 out | $0,00334 |

Zusätzlich vorab geprüft (40 Fälle): `gpt-4.1-mini` liegt qualitativ zwischen
beiden, kostet aber mehr als nano. Kein Grund, die ältere Generation zu nehmen.

**Entscheidung: zwei Modelle statt einem.**
- **Urteil → `gpt-5.4-nano`** (`OPENAI_MODEL_URTEIL`). Das ist der Massenaufruf,
  einer je Dokument und Nutzer. Bei identischer Trefferquote ein Viertel der
  Kosten; der Rückstand liegt allein bei zwei zusätzlich durchgelassenen
  Verwechslungen, und beide waren Grenzfälle.
- **Regel-Erzeugung → `gpt-5.4-mini`** (`OPENAI_MODEL_REGEL`). Nur ein Aufruf je
  Thema, aber er entscheidet über den gesamten Vorfilter: eine schlechte Regel
  verliert Dokumente lautlos, und das merkt niemand. Hier zu sparen wäre am
  falschen Ende.

**Was das im Betrieb kostet:**

| Vorgang | Kosten |
|---|---|
| Eine Vorschau (Regel + 20 Urteile) | **rund 2 Cent** |
| Ein 90-Tage-Rückblick (60 Urteile) | rund 5 Cent |
| Laufender Betrieb bei 16 Abos (~27 Urteile/Tag) | **unter 1 $/Monat** |
| Tagesdeckel der Beta-Seite (150 Vorschauen) | maximal 3,17 $/Tag |

Zum Vergleich: Mit `gpt-5.4-mini` für alles läge der laufende Betrieb bei rund
2,71 $/Monat. Der absolute Unterschied ist klein, die Relation aber deutlich,
und bei einem späteren Vollausbau mit vielen Abos skaliert genau dieser Posten.

### 12.6 Wechsel auf `gpt-6-luna` (2026-09-24)

Neu gemessen, weil das Goldset aus §12.5 nicht mehr existierte: 10 Themen (9 echte
Abo-Sätze, 1 Redaktionsthema) plus 5 knifflige Formulierungen (Tippfehler, Kürzel,
sehr knapp), Korpus 24.042 Dokumente. 160 Urteile (74 Treffer, 86 Nicht-Treffer),
je Variante zwei Läufe; Wahrheit = Konsens aller Varianten, die 18 Streitfälle
entschied ein blinder Prüfer. Rohdaten und Skripte lagen im Session-Scratchpad
(`eval-abo/`), nicht im Repo.

**Urteil → `gpt-6-luna` ohne Denken** (`reasoning_effort=none`; **seit 2026-09-25
`medium`, s. §12.7**):

| Variante | Treffer (Lauf 1/2) | Verwechslungen abgewehrt | gleich in beiden Läufen | Kosten je Urteil |
|---|---|---|---|---|
| nano low (bisher) | 72/73 von 74 | 75/73 von 86 | 153/160 | 0,098 ct |
| **luna none** | 73/73 | **84/82** | **158/160** | **0,045 ct** |
| luna low | 73/72 | 83/77 | 153/160 | 0,047 ct |
| luna medium | 74/73 | 82/81 | 154/160 | 0,049 ct |

Mehr Denken half hier nicht: low schwankte zwischen den Läufen, medium hielt einen
Einzelhandels-B-Plan zweimal für ein Wohnbaugebiet. Der Vorsprung gegenüber nano
liegt in den Fehlalarmen und hängt an den 18 Streitfällen, also am Urteil eines
Prüfers.

**Regel → `gpt-6-luna` mit `medium`** (15 Formulierungen × 3 Regeln; Recall = Soll-
Treffer, die die volle Regel samt 400er-Volltextgrenze durchlässt):

| Variante | Recall gesamt | davon knifflige Sätze | Tippfehler „schwimbad": Regeln ohne „freibad" | Latenz Median/p90 |
|---|---|---|---|---|
| mini low (bisher) | 298/315 | 83/93 | 2 von 3 | 2,5/3 s |
| luna low | 301/315 | 88/93 | 1 von 3 | 5/7 s |
| **luna medium** | 300/315 | **90/93** | **0 von 3** | 9/15 s |

Insgesamt liegt der Recall im Rauschen; medium ist bei Tippfehlern und Kürzeln am
robustesten, und genau dort verliert eine Regel Dokumente lautlos. Den Preis (rund
9 s mehr Wartezeit je Vorschau) zahlt die Redaktion einmal je Abo.

**Kosten:** eine Vorschau (Regel + 20 Urteile) rund 1 statt 2,3 ct, laufender
Betrieb bei 16 Abos rund 0,40 statt 0,80 $/Monat, Tagesdeckel höchstens 1,45 statt
3,45 $. Gerechnet ohne Cache-Rabatt.

**Wo das steht:** `llm.STELLEN` hält das Paar je Stelle, überschreibbar per
`OPENAI_MODEL_REGEL`/`OPENAI_EFFORT_REGEL` bzw. `…_URTEIL` am Dienst. Bis 2026-09-24
setzte `setup_abo_service.sh` die Modell-Env fest am Dienst; sie schlug die
Code-Defaults, deshalb setzt das Skript sie nicht mehr.

### 12.7 Urteil auf `medium` (2026-09-25)

Nachgemessen, weil `none` beim Lesen der Meldungen streng wirkte. Anders als in
§12.6 lief jedes Thema samt einer fertig erzeugten **Regel** durch, darunter drei
knifflige („schwimbad melle", „Kita-Plätze in Georgsmarienhütte", „Radwege im
Landkreis"). Kandidaten aus den letzten 180 Tagen,
je Thema die 8 bestgerankten plus 6 zufällige: 205 Paare, je Stufe zwei Läufe, 1.640
Aufrufe, keiner gescheitert. Wahrheit: 172 Fälle einstimmig über alle acht Läufe;
die 33 Streitfälle entschieden je zwei blinde Prüfer, bei zwei Uneinigkeiten
entschied der Text. Gegenprobe an 20 einstimmigen Fällen: 19 bestätigt, der eine
Fehler ist allen Stufen gemeinsam.

| Effort | Treffer (L1/L2 von 89) | Fehlalarme abgewehrt (von 116) | Fehler gesamt | gleich in beiden Läufen | Latenz Median/p90 | Kosten je Urteil |
|---|---|---|---|---|---|---|
| none (bisher) | 76/80 | **111/111** | 18/14 | 193/205 | 1,9/2,3 s | 0,047 ct |
| low | 82/83 | 107/108 | 16/14 | 195/205 | 2,1/3,3 s | 0,050 ct |
| **medium** | **85/85** | 108/109 | **12/11** | **198/205** | 2,4/4,0 s | 0,053 ct |
| high | 85/84 | 107/106 | 13/15 | 193/205 | 2,6/5,5 s | 0,055 ct |

`none` war zu streng: es verwarf Radweg-Beschlüsse, die Kita-Bedarfsplanung und den
Controllingbericht zum Melle-Bad, die die Prüfer als Treffer sahen. Das gilt auch
ohne die kniffligen Sätze (13 statt 18 Fehler über beide Läufe). Die
Abwägung folgt dem Urteils-Prompt: ein verpasster Treffer fällt im Betrieb niemandem
auf, ein Fehlalarm schon — hier stehen 5-13 mehr Treffer je Lauf gegen 2-3
Fehlalarme. Der Unterschied zu §12.6 liegt vermutlich an den Themen: dort
überwogen Verwechslungen, hier breite Themen mit echten Randtreffern.
Das Ergebnis hängt an 33 Streitfällen und bleibt gleich, wenn man die zwei Einzel-
entscheidungen umdreht. Rohdaten und Skripte lagen wieder im Session-Scratchpad
(`eval-urteil/`).

---

## 13. Nachträgliches Bearbeiten (gebaut 2026-08-24)

Entscheidung 28 sah „Regelversionierung" für Phase 2 vor. Gebaut wurde davon
die **Bearbeitung selbst**, ohne Versionierung — begründet unten.

### 13.1 Was geht

`POST /abo/<id>/aendern` schreibt in EINEM CAS-Vorgang vier Felder:
`regel`, `satz`, `titel`, `rhythmus`. Bildschirm:
`/themen-monitoring/<id>/bearbeiten`, gespiegelt vom Anlege-Bildschirm.

- **Regel per Freitext** — derselbe Aufruf wie beim Anlegen
  (`POST /entwurf` mit `entwurf` + `hinweis`), mit Vorschau vor dem Speichern.
- **Satz** — wird vom Modell beim Nachschärfen mitgeschrieben oder von Hand
  geändert.
- **Titel** — Eingabefeld; folgt dem Modellvorschlag, bis jemand ihn tippt.
- **Rhythmus** — täglich/wöchentlich, ohne löschen und neu anlegen.

Unangetastet: `zustellung` (inkl. `geliefert`), `gebiet`, `geteilt`, `aktiv`,
`erstellt`, `email`, `id`. Beispiel-Abos 403, Personen-Abos 400.

### 13.2 Die drei Regeln, die den Ausschlag gaben

1. **Der Satz ist die Urteilsgrundlage, nicht die Regel.** Deshalb schreibt das
   Modell ihn beim Nachschärfen mit fort (`REGEL_SCHEMA_MIT_SATZ`, nur im
   `bisher`-Zweig — der Anlage-Pfad bleibt bytegleich, weil `llm.strict_schema`
   jedes Property zur Pflicht macht).
2. **Eine geänderte Regel wirft den Rückblick weg, eine geänderte Beschriftung
   nicht** (`REGEL_WIRKFELDER`). Der geleerte Rückblick ist zugleich der
   Heilungspfad: `abo_lauf` rechnet bei leerem Feld das 90-Tage-Fenster still
   neu.
3. **Speichern und Neurechnen sind zwei Aufrufe.** Das Speichern kostet kein
   Modell und soll sicher sein; der Rückblick hängt am Vorschau-Kontingent.

### 13.3 Warum KEINE Regelversionierung

`regel_version`/`regel_historie` (§3.1) wurden erwogen und verworfen. Ihr
Hauptargument war, eine Trefferliste kennzeichnen zu können, die noch zur alten
Regel gehört. Genau diese Liste gibt es nach dem Bearbeiten aber nicht mehr:
sie wird geleert und neu gerechnet. Was bleibt, ist ein Prüfpfad — und den
trägt das Nutzungs-Protokoll (`abo_geaendert` mit alter und neuer Regel, altem
und neuem Satz), ohne ein Feld am Abo.

Offen geblieben (bewusst, kein bekannter Bedarf): Historie-Anzeige, „Regel
zurücksetzen", ein `basis_version`-Konflikt (409) für zwei gleichzeitig offene
Tabs desselben Besitzers. Der CAS-Write verhindert dabei Datenverlust am
Bestand, nicht das gegenseitige Überschreiben derselben Regel.

### 13.4 Nebenbefund, mit behoben

`POST /abo/<id>/rueckblick` hatte **keinen Besitzer-Check**: mit einem gültigen
Token ließ sich für ein fremdes Abo Modellgeld ausgeben und dessen Rückblick
überschreiben. Jetzt greift dort `fremdes_abo` (Muster wie beim Löschen — ohne
Token bleibt der Alt-Weg unverändert).

### 13.5 Die Warums im Detail

**Die Regel ändert sich per Freitext, und der SATZ muss mitwandern.**
Vertieft §13.1–13.4 um die Begründungen, die dem Code nicht anzusehen sind.

Bis dahin hieß „Thema ändern" löschen und neu anlegen — und das kostet `zustellung.geliefert`, die Liste des bereits Gemeldeten: der halbe Altbestand käme am nächsten Morgen erneut per Mail.
`POST /abo/<id>/aendern` schreibt deshalb genau vier Felder (`regel`, `satz`, `titel`, `rhythmus`) und lässt den gesamten Betriebszustand in Ruhe.
Fünf Dinge, die man dem Code sonst nicht ansieht:
1. **Die natürlichsprachliche Bearbeitung war schon da, nur ohne Ziel.**
   `POST /entwurf` mit `{satz, entwurf: <bisherige Regel>, hinweis: <Wunsch>}` ist seit dem Anlege-Flow genau dieser Mechanismus („Ändere nur, was der Wunsch verlangt", `abo_prompts.regel_user`). Es fehlte allein der Schreibpfad auf ein gespeichertes Abo.
   Deshalb gibt es keinen zweiten Vorschau-Endpunkt und keinen zweiten Prompt.
2. **Das Urteil prüft gegen den SATZ, nicht gegen die Regel** (`abo_service._urteile`: `themen=[{"satz": regel.satz …}]`). Ein Nachschärfen, das nur die Regel umbaut, ließe Vorfilter und Urteil auseinanderlaufen — der Filter sucht „Netzanschluss", das Urteil verwirft ihn, weil der alte Satz nur von Solar spricht.
   Beim Nachschärfen schreibt das Modell deshalb **auch den Satz fort** (`abo_thema.fortgeschriebener_satz`). Der Rückfall ist der ALTE Satz, nicht eine mechanische Verkettung aus Satz und Wunsch: der Satz steht dem Redakteur vor dem Speichern im Feld, ein zusammengeklebter läse sich wie ein Fehler.
   Gehorcht das Modell nicht, sagt der Bildschirm es ausdrücklich, statt es zu verschlucken.
3. **Zwei Schemata statt eines optionalen Feldes.**
   `llm.strict_schema` zwingt bei OpenAI JEDES Property in `required`; ein `satz`-Feld im Basis-Schema verlangte also auch beim ANLEGEN eine Satz-Antwort und veränderte einen Pfad, an dem sich nichts ändern soll.
   Deshalb `REGEL_SCHEMA` (Anlage, bytegleich zu vorher) und `REGEL_SCHEMA_MIT_SATZ` (Nachschärfen).
4. **Eine geänderte Regel wirft den Rückblick weg, eine geänderte Beschriftung nicht.**
   Was zählt, sind die WIRKfelder (`abo_service.REGEL_WIRKFELDER`: `satz`, `slugs`, `orte`, `any_of`, `not`) — `titel`, `begruendung` und `rueckfrage` beschreiben die Regel, sie wirken nicht.
   Sonst kostete ein neuer Name 5 Cent und anderthalb Minuten Neuberechnung.
   Der weggeworfene Rückblick ist zugleich der Heilungspfad: `rueckblick = None` ist genau die Bedingung, unter der `abo_lauf` das 90-Tage-Fenster von selbst neu rechnet (still, ohne Mails). Bricht die sofortige Neuberechnung im Browser ab, steht spätestens am nächsten Morgen der richtige Stand da — und bis dahin nirgends eine Trefferliste zur alten Regel, auch nicht bei Kolleginnen und Kollegen im Reiter „Themen der Redaktion".
5. **Speichern und Neurechnen sind ZWEI Aufrufe.**
   Das Speichern ist schnell, kostet kein Modell und soll sicher sein; der Rückblick dauert 40 bis 90 s, hängt am Vorschau-Kontingent und kann mit 429 scheitern.
   In einem Endpunkt wäre nach einem Fehler unklar, ob die Änderung drin ist.
   Beim Umbau mit erledigt: `POST /abo/<id>/rueckblick` hatte **keinen** Besitzer-Check — mit vorgelegtem Token ließ sich fremdes Modellgeld ausgeben und an ein fremdes Abo schreiben.
   Tests: `test_abo_haertung.py`, `test_abo_thema.py`.

---

## 14. Inhaltsauszug je Treffer (gebaut 2026-09-25)

Die Themen-Mail zeigte die Begründung des Urteils: sie sagt, **warum** ein Dokument
passt („behandelt damit den Vorgang"), nicht, **was** drinsteht. Gewünscht war, wie
beim Personen-Abo (`abo_wortmeldung`), eine Kurzzusammenfassung mit Beleg.

**Was gebaut ist.** `abo_inhalt.py` liest je neuem Treffer und Themensatz den
Volltext (Vorlage samt Anlagen; bei Sitzungsdokumenten nur die TOP-Abschnitte zum
Thema) und liefert je Fundort `{top, zusammenfassung, zitat}`, bei Protokollen und
Beschlussübersichten je TOP. Das Zitat ist wörtlich geprüft (`ist_woertlich`), eine
Stelle ohne echten Beleg fällt weg. Das Ergebnis steht als `inhalt: {version,
stellen}` am Treffer, also in Mail **und** Rückblick. Nebenbei prüft die Stufe die
Fundstelle des Urteils: `fundstelle_geprueft: false` heißt, sie steht so nicht im
Dokument; Mail und Frontend zitieren sie dann nicht. In der ersten Probe (10
Treffer aus Test-Abos) waren das 6 von 10, meist wegen eingefügter „…".

**Die Warums.**
1. **Eigener Aufruf nach dem Urteil, nicht ein erweitertes Urteil.** Gewählt, weil
   gründlicher bei Protokollen mit mehreren TOPs, und `abo_urteil` bleibt, wie es
   gemessen ist (§12.7). Kosten ≈ 0,1 ct je Aufruf, gedeckelt über
   `ABO_INHALT_DECKEL` (`docs/infra.md`, Abo-Lauf).
2. **Nur im Zustell-Lauf, nur für neue Treffer.** Vorschau, Browser-Rückblick und
   Erst-Rückblick bleiben ohne Auszug: dort wartet ein Mensch bzw. wären es 20 bis
   60 Aufrufe ohne Mail. Die Ansichten fallen auf die Begründung zurück.
3. **Memo-Schlüssel ist (Treffer-Id, Satz), nicht das Abo.** Ein übernommenes Thema
   (`abo_teilen`) trägt denselben Satz und kostet keinen zweiten Aufruf.
4. **Fenster an die seltenen Themenbegriffe, ohne Orte.** Bei langen Vorlagen legt
   `kontext` die Fenster um die seltensten `any_of`-Begriffe. Erster Stand nahm die
   ersten Treffer aller Begriffe samt Orten: in einer städtischen
   Investitionsplanung acht Mal der Stadtname auf Seite 1, der gesuchte Posten
   fiel heraus und das Modell fand nichts.
5. **Alles Modellformulierte ist gekennzeichnet**, auch die Begründung im Rückfall:
   `KI_ETIKETT` je Stelle, `KI_HINWEIS` in der Fußzeile. Über dem Zitat steht
   `ZITAT_ETIKETT` („Wörtliches Zitat aus dem Dokument“) nur, wenn es geprüft ist;
   die ungeprüfte Fundstelle des Urteils (Altbestand, Vorschau, kein Volltext)
   trägt `ZITAT_UNGEPRUEFT`. Frontend-Zwilling `frontend/lib/abo-treffer.ts`
   (`trefferStellen`, `zitatEtikett`).
6. **Der Rückblick verliert den Auszug nicht.** Ein gemeldetes Dokument kommt im
   14-Tage-Fenster täglich wieder, dann ohne Auszug.
   Der Rückblick-Knopf im Browser rechnet die Liste neu. Beide Wege führen gleiche
   Ids über `abo_treffer.zusammengefuehrt` zusammen: ein leerer Wert ersetzt nie
   einen gefüllten, und eine geänderte Fundstelle verliert ihr altes
   `fundstelle_geprueft`.
7. **Eine leere Antwort ist kein Ausfall.** Findet das Modell nichts Belastbares
   oder besteht kein Zitat die Prüfung, geht der Treffer mit der Begründung raus
   und zählt nicht fürs Leer-Signal: sonst schaltete ein einziger solcher Treffer
   an einem ruhigen Tag den Deadman stumm.

**Anzeige-Regeln an der Quelle** (`abo_treffer.py`, gerufen aus
`abo_service._treffer`): `titel` (Sitzungsdokumente heißen „Protokoll: Ortsrat
Kalkriese, 09.06.2026" statt „Protokoll öffentlich"), `doktyp_label` („Beschlussübersicht",
bei Vorlagen die Vorlagenart) und die entzitierte `fundstelle` (vorher „„…““).
Altbestand im Rückblick trägt die Felder nicht; die Rückfälle stehen in
`frontend/lib/abo-treffer.ts`. `entzitiert` hat dort einen Zwilling mit denselben
Testfällen.
