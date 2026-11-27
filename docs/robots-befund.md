# robots.txt-Befund

Stand 2026-11-26, erzeugt von `robots_befund.py` mit User-Agent `RatsMonitorBot/1.0`. Abgerufen wurde je Host nur die robots.txt.

Geprüft wird je Kommune ihre Basis-URL und jeder Pfad, den ihr Adapter abruft (`robots_befund.PFADE`), nach der Auslegung in `robots_txt.py` (RFC 9309, längste Regel gewinnt; 401/403, 408/429, 5xx und Netzfehler heißen verboten, 404 und übrige 4xx erlaubt; ohne Gruppe für uns oder `*` gilt eine Sperre für Googlebot oder Bingbot auch für uns). Die Rohtexte am Ende stehen vollständig da; liefert ein Host HTML statt einer robots.txt, steht dort nur dieser Hinweis.

| Host | Slugs | robots.txt | Urteil |
|---|---|---|---|
| `amt-sylt.gremien.info` | `amtsylt` | 200 | erlaubt |
| `badessenris.itebo.de` | `badessen` | 200 | erlaubt |
| `badlaer.ris.itebo.de` | `badlaer` | 200 | erlaubt |
| `belmris.itebo.de` | `belm` | 200 | erlaubt |
| `bohmteris.itebo.de` | `bohmte` | 200 | erlaubt |
| `buergerinfo.norden.de` | `norden` | 404 | erlaubt |
| `demokratisch.osnabrueck.de` | `osnabrueck (Bürgerforen)` | 200 | erlaubt |
| `dornum.gremien.info` | `dornum` | 200 | erlaubt |
| `fuerstenauris.itebo.de` | `fuerstenau` | 200 | erlaubt |
| `glandorfris.itebo.de` | `glandorf` | 200 | erlaubt |
| `gmh.ris.itebo.de` | `georgsmarienhuette` | 404 | erlaubt |
| `hilter.ris.itebo.de` | `hilter` | 200 | erlaubt |
| `kis.lkos.de` | `lkos` | 404 | erlaubt |
| `neuenkirchenris.itebo.de` | `neuenkirchen` | 200 | erlaubt |
| `norderney.ris.itebo.de` | `norderney` | 200 | erlaubt |
| `papenburg.gremien.info` | `papenburg` | 200 | erlaubt |
| `ratsinfo.sande.de` | `sande` | 200 (HTML statt robots.txt, keine Regeln) | erlaubt |
| `ratsinfo.uetersen.de` | `uetersen` | 200 | erlaubt |
| `ratsinfo.wangerland.org` | `wangerland` | 200 (HTML statt robots.txt, keine Regeln) | erlaubt |
| `ratsinformation.wilhelmshaven.de` | `wilhelmshaven` | 404 | erlaubt |
| `ris.bersenbrueck.de` | `bersenbrueck` | 200 | erlaubt |
| `ris.stadt-bramsche.de` | `bramsche` | 200 | erlaubt |
| `rothenfelde.ris.itebo.de` | `badrothenfelde` | 200 | erlaubt |
| `session.landkreis-aurich.de` | `lkaurich` | 404 | erlaubt |
| `session.melle.info` | `melle` | 200 | erlaubt |
| `sessionnet.amt-itzehoe-land.de` | `itzehoeland` | 404 | erlaubt |
| `sessionnet.aurich.de` | `aurich` | 200 (HTML statt robots.txt, keine Regeln) | erlaubt |
| `westerland.gremien.info` | `gemeindesylt` | 200 | erlaubt |

## Verbotene Pfade

Keiner.

## Rohtexte

### amt-sylt.gremien.info

Status: 200

```
User-agent: *
Disallow: /config/
Disallow: /documents.php
```

### badessenris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### badlaer.ris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### belmris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### bohmteris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### buergerinfo.norden.de

Status: 404

### demokratisch.osnabrueck.de

Status: 200

```
User-agent: Bytespider
Disallow: /

User-agent: Amazonbot
Disallow: /

User-agent: SiteCheckerBotCrawler
Disallow: /

User-agent: ClaudeBot
Disallow: /

User-agent: Baiduspider
Disallow: /

User-agent: GPTBot
Disallow: /

User-agent: CCBot
Disallow: /

User-agent: *
Disallow: /typo3/
Disallow: /de/suche/

Sitemap: https://www.osnabrueck.de/de/sitemap.xml

Sitemap: https://bauen.osnabrueck.de/de/sitemap.xml
Sitemap: https://bildet.osnabrueck.de/de/sitemap.xml
Sitemap: https://demokratisch.osnabrueck.de/de/sitemap.xml
Sitemap: https://entwickelt.osnabrueck.de/de/sitemap.xml
Sitemap: https://erleben.osnabrueck.de/de/sitemap.xml
Sitemap: https://erleben.osnabrueck.de/en/sitemap.xml
Sitemap: https://erleben.osnabrueck.de/nl/sitemap.xml
Sitemap: https://friedensstadt.osnabrueck.de/de/sitemap.xml
Sitemap: https://friedensstadt.osnabrueck.de/en/sitemap.xml
Sitemap: https://informiert.osnabrueck.de/de/sitemap.xml
Sitemap: https://mobil.osnabrueck.de/de/sitemap.xml
Sitemap: https://nachhaltig.osnabrueck.de/de/sitemap.xml
Sitemap: https://staerkt.osnabrueck.de/de/sitemap.xml

Sitemap: https://familienbuendnis.osnabrueck.de/de/sitemap.xml

Sitemap: https://www.remarque.de/de/sitemap.xml
```

### dornum.gremien.info

Status: 200

```
User-agent: *
Disallow: /config/
Disallow: /documents.php
```

### fuerstenauris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### glandorfris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /
```

### gmh.ris.itebo.de

Status: 404

### hilter.ris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### kis.lkos.de

Status: 404

### neuenkirchenris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### norderney.ris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### papenburg.gremien.info

Status: 200

```
User-agent: *
Disallow: /config/
Disallow: /documents.php
```

### ratsinfo.sande.de

Status: 200

HTML statt robots.txt (keine Regeln)

### ratsinfo.uetersen.de

Status: 200

```
User-agent: *
Disallow: /config/
Disallow: /documents.php
```

### ratsinfo.wangerland.org

Status: 200

HTML statt robots.txt (keine Regeln)

### ratsinformation.wilhelmshaven.de

Status: 404

### ris.bersenbrueck.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### ris.stadt-bramsche.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### rothenfelde.ris.itebo.de

Status: 200

```
User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: /
```

### session.landkreis-aurich.de

Status: 404

### session.melle.info

Status: 200

```
User-agent: *
Disallow: /ri
Disallow: /data
Disallow: /pdf_melle

User-agent: SEMrushBot
Disallow: /

User-agent: Mediatoolkitbot
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: Amazonbot 
Disallow: / 

User-agent: GPTbot 
Disallow: /
```

### sessionnet.amt-itzehoe-land.de

Status: 404

### sessionnet.aurich.de

Status: 200

HTML statt robots.txt (keine Regeln)

### westerland.gremien.info

Status: 200

```
User-agent: *
Disallow: /config/
Disallow: /documents.php
```
