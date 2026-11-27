# rats-monitor

> **Lieber nutzen statt betreiben?** Den Ratsmonitor gibt es als fertigen Dienst für Redaktionen: **[ratsmonitor.com](https://ratsmonitor.com/)**. Betrieb, Server, KI-Zusammenfassungen und die laufende Pflege der Portale sind dort erledigt, um die Technik müsst ihr euch nicht kümmern. Er deckt mehr Kommunen ab als dieser offene Stand und wird ständig weiterentwickelt.

Recherche- und Frühwarnwerkzeug für Lokalredaktionen. rats-monitor sammelt Vorlagen, Beschlüsse, Protokolle und Tagesordnungen aus kommunalen Ratsinformationssystemen, macht sie im Volltext durchsuchbar (auch gescannte Protokolle per OCR) und meldet Neues zu verfolgten Themen, Gremien und Personen.

Entstanden 2026 im Media Tech Lab Fellowship (Media Lab Bayern) mit der Neuen Osnabrücker Zeitung als Sparring-Partnerin. Die Idee und die redaktionelle Begleitung kamen von [Sebastian Stricker](https://www.noz.de/kontakt/autor/Sebastian-Stricker-20001062) (Neue Osnabrücker Zeitung / NOZ). Dieses Repository enthält den Stand zum Ende des Fellowships.

## Aufbau

- `pipeline/`: Python-Pipeline mit Adaptern je RIS-Familie (SessionNet, ALLRIS, gremien.info, regisafe, ALLRIS net, OParl), Speicherung als PDF und JSON in Google Cloud Storage, Volltext, Zusammenfassungen und Abos. Die Tests liegen daneben (`test_*.py`, Testdaten in `pipeline/tests/`) und laufen aus diesem Ordner: `cd pipeline && pytest`. Auch die Python-Befehle in `docs/` gehen von `pipeline/` als Arbeitsordner aus.
- `scripts/`: Einrichtungs-Skripte für Google Cloud (Jobs, Dienste, Scheduler, Secrets), aufzurufen aus dem Repository-Stamm, etwa `bash scripts/setup_gcp.sh`.
- `frontend/`: Next.js-Oberfläche für die Redaktion.
- `docs/`: technische Notizen aus der Entwicklung.
- `Dockerfile`: ein gemeinsames Image für alle Jobs und Dienste der Pipeline, gebaut aus dem Repository-Stamm.

Die Konfiguration ist auf eine eigene Google-Cloud-Umgebung ausgelegt. Projekt, Buckets, Adressen und Schlüssel sind Platzhalter (`example-…`) und müssen ersetzt werden.

## Hinweise

- Die Pipeline prüft vor jedem Abruf die robots.txt des Portals und fragt nur ab, was sie erlaubt; sie meldet sich ehrlich als `RatsMonitorBot/1.0` (per `RATSMONITOR_USER_AGENT` mit eigener Kontaktangabe überschreibbar) und löst keine Captchas oder Bot-Sperren. Innerhalb eines Laufs liegt zwischen zwei Abrufen eines Portals mindestens eine Sekunde. Nach einer Sperrseite, einem HTTP 429 oder wiederholten 403 fragt der Lauf dieses Portal nicht weiter an, und die regelmäßigen Sammelläufe (stündlich, Sitzungskalender, Mandatsträger, Beratungsfolge) lassen es danach mindestens einen Tag aus. Wer Portale abfragt, prüft darüber hinaus selbst, ob das im jeweiligen Fall zulässig ist (Nutzungsbedingungen, Last auf den Servern). Den aktuellen Stand je Portal zeigt [docs/robots-befund.md](docs/robots-befund.md).
- Es gibt keinen Support und keine Garantie, dass die Adapter mit dem aktuellen Stand der Portale funktionieren. Pull Requests werden nicht angenommen.

## Datenquellen

Die Gebietskarten beruhen auf den Verwaltungsgebieten VG250 des Bundesamts für Kartographie und Geodäsie, © GeoBasis-DE / BKG (2026), Lizenz [Datenlizenz Deutschland Namensnennung 2.0](https://www.govdata.de/dl-de/by-2-0). Die Daten wurden verändert: Die Gemeindeflächen sind vereinfacht, zu Samtgemeinden, Ämtern, Kreisen und Gebieten zusammengefasst, nach Web-Mercator projiziert und in SVG-Pfade umgerechnet (Ablauf in [frontend/scripts/karten/README.md](frontend/scripts/karten/README.md)). Jede Karte trägt deshalb den Vermerk „© GeoBasis-DE / BKG (2026), Daten verändert“.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Das gilt für den Code dieses Repositorys und bleibt von der folgenden Abhängigkeit unberührt.

PyMuPDF steht unter der AGPL-3.0 oder einer kommerziellen Lizenz von Artifex. Das Dockerfile installiert es über `pipeline/requirements.txt` mit. Wer die Pipeline als Netzwerkdienst für Dritte betreibt oder ein daraus gebautes Docker-Image weitergibt, muss deshalb die Bedingungen der AGPL-3.0 erfüllen, eine kommerzielle Lizenz bei Artifex erwerben oder PyMuPDF ersetzen. Genutzt wird es nur an drei Stellen, jeweils erst beim Aufruf importiert: in `pdfmarkup.py` (Fett und Durchstreichung in Änderungsanträgen), in `docai_ocr.py` für die Seitenzahl (ohne PyMuPDF zählt pdfminer.six) und in `ocr_backfill.py` für das Prüf-PDF, mit dem der OCR-Lauf testet, ob Document AI antwortet.

Impressum: https://ratsmonitor.com/impressum
