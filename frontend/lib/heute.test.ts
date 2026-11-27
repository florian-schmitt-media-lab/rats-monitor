import { describe, expect, it } from "vitest";
import { gemeindeSchluessel } from "./preferences";
import {
  anstehendeSitzungen,
  ausschnitt,
  baueFeed,
  begruessung,
  eigeneThemenAbos,
  feedZiel,
  kartenZustand,
  abosWerdenGeladen,
  gebietsUebersicht,
  stundeInBerlin,
  type VorlageLike,
} from "./heute";

describe("begruessung", () => {
  it("grüßt am Vormittag mit dem Vornamen", () => {
    expect(begruessung(9, "Alex Muster")).toBe("Guten Morgen, Alex");
  });
});

describe("begruessung ohne Anmeldung", () => {
  it("grüßt auch ohne Namen, statt eine Lücke zu lassen", () => {
    expect(begruessung(9, null)).toBe("Guten Morgen");
    expect(begruessung(14, "")).toBe("Guten Tag");
    expect(begruessung(20, undefined)).toBe("Guten Abend");
  });
});

// --- Feed „Neu seit deinem letzten Besuch" ---------------------------------

const vorlage = (over: Partial<VorlageLike> = {}): VorlageLike => ({
  id: "v1",
  slug: "melle",
  stadt: "Melle",
  kommune: "Melle",
  vorlagennummer: "01/2026/0209",
  betreff: "46. Änderung des Flächennutzungsplans",
  vorlagenart: "Beschlussvorlage",
  freigabedatum: "2026-08-05",
  detail_url: "https://ris.example/vo/1",
  pdf_view_url: "https://gcs.example/melle/v1.pdf",
  dokumente: [],
  beratungen: [],
  ...over,
});

const sitzungsdok = (over: Record<string, unknown> = {}) => ({
  key: "https://gcs.example/melle/sitzungen/n1.pdf",
  sitzungId: "melle:4711",
  slug: "melle",
  stadt: "Melle",
  kommune: "Melle",
  gremium: "Rat der Stadt Melle",
  sitzungsdatum: "2026-06-11",
  freigabedatum: "2026-08-04",
  detailUrl: null,
  doktyp: "niederschrift",
  bucket: "protokoll" as const,
  label: "Niederschrift",
  url: "https://gcs.example/melle/sitzungen/n1.pdf",
  ...over,
});

describe("baueFeed mit Sitzungsvorschauen", () => {
  it("hängt die Vorschau an den Einladungs-Eintrag derselben Sitzung", () => {
    const [e] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [sitzungsdok({ bucket: "einladung", doktyp: "einladung" })],
      sitzungsVorschauen: { "melle:4711": "Im Rat steht der Haushalt im Mittelpunkt." },
    });
    expect(e.zusammenfassung).toBe("Im Rat steht der Haushalt im Mittelpunkt.");
  });

  it("lässt die Niederschrift ohne Vorschau — sie beschreibt, was ANSTEHT", () => {
    // Der Text entsteht aus der Einladung und kündigt die Sitzung an
    // („steht im Mittelpunkt"). Über einer Niederschrift gelesen behauptet er
    // etwas Falsches über eine längst gelaufene Sitzung.
    const [e] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [sitzungsdok()],
      sitzungsVorschauen: { "melle:4711": "Im Rat steht der Haushalt im Mittelpunkt." },
    });
    expect(e.zusammenfassung).toBeUndefined();
  });

  it("kommt ohne Vorschauen aus", () => {
    const [e] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [sitzungsdok({ bucket: "einladung", doktyp: "einladung" })],
    });
    expect(e.zusammenfassung).toBeUndefined();
  });
});

describe("baueFeed und die Vorlagenart", () => {
  // Ohne sie weiß "Neu erstellen" im Feed nicht, ob die Art einen Prompt hat,
  // und eine Art ohne Prompt zeigte einen toten Knopf.
  it("reicht die Vorlagenart einer Vorlage durch", () => {
    const [e] = baueFeed({ vorlagen: [vorlage({ vorlagenart: "Sitzungsvorlage" })], sitzungsdokumente: [] });
    expect(e.vorlagenart).toBe("Sitzungsvorlage");
  });
});

describe("baueFeed", () => {
  it("stellt das Neueste nach oben, unabhängig von der Eingabereihenfolge", () => {
    const feed = baueFeed({
      vorlagen: [
        vorlage({ id: "alt", freigabedatum: "2026-08-01" }),
        vorlage({ id: "neu", freigabedatum: "2026-08-06" }),
      ],
      sitzungsdokumente: [],
    });
    expect(feed.map((e) => e.id)).toEqual(["neu", "alt"]);
  });

  it("nimmt die Mitgliedsgemeinde mit, damit das Gebiet im Browser greifen kann", () => {
    // Der Vorlagen-Index bleibt auf dem Server (~6 MB); ohne diese beiden
    // Facetten am Eintrag könnte die Ansicht das persönliche Gebiet gar nicht
    // anwenden.
    const [e] = baueFeed({
      vorlagen: [
        vorlage({ slug: "fuerstenau", stadt: "Fürstenau", kommune: "Gemeinde Berge" }),
      ],
      sitzungsdokumente: [],
    });
    expect(e.stadtFacet).toBe("Samtgemeinde Fürstenau");
    expect(e.gemeindeFacet).toBe("Gemeinde Berge");
  });

  it("trägt die Quell-Id, unter der das Dokument auch im Abo-Dienst auftaucht", () => {
    // `id` ist der Schlüssel des Gelesen-Zustands und bei Sitzungsdokumenten
    // die Dokument-URL — die kennt der Abo-Dienst nicht. Für den Abgleich mit
    // den Themen-Treffern braucht es die Id aus explorer.json bzw.
    // sitzungen.json.
    const [vorlageEintrag] = baueFeed({
      vorlagen: [vorlage({ id: "melle:9100444" })],
      sitzungsdokumente: [],
    });
    expect(vorlageEintrag.quellId).toBe("melle:9100444");

    const [sitzungsEintrag] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [
        {
          key: "https://gcs.example/melle/sitzungen/n1.pdf",
          sitzungId: "melle:4711",
          slug: "melle",
          stadt: "Melle",
          kommune: "Melle",
          gremium: "Rat der Stadt Melle",
          sitzungsdatum: "2026-06-11",
          freigabedatum: "2026-08-04",
          detailUrl: null,
          doktyp: "niederschrift",
          bucket: "protokoll",
          label: "Niederschrift",
          url: "https://gcs.example/melle/sitzungen/n1.pdf",
        },
      ],
    });
    expect(sitzungsEintrag.id).toBe("https://gcs.example/melle/sitzungen/n1.pdf");
    expect(sitzungsEintrag.quellId).toBe("melle:4711");
  });

  it("trägt den Kommunen-Slug für Dateinamen und Nutzungsstatistik der Knopfleiste", () => {
    const [v] = baueFeed({
      vorlagen: [vorlage({ id: "melle:1", slug: "melle" })],
      sitzungsdokumente: [],
    });
    expect(v.slug).toBe("melle");

    const [s] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [
        {
          key: "k",
          sitzungId: "beispielhausen:9",
          slug: "beispielhausen",
          stadt: "Beispielhausen",
          kommune: "Beispielhausen",
          gremium: "Rat",
          sitzungsdatum: "2026-06-11",
          freigabedatum: "2026-08-04",
          detailUrl: null,
          doktyp: "niederschrift",
          bucket: "protokoll",
          label: "Niederschrift",
          url: "https://gcs.example/n.pdf",
        },
      ],
    });
    expect(s.slug).toBe("beispielhausen");
  });
});

// Späte Protokolle sind der eigentliche Grund für die Heute-Ansicht: Eine
// Niederschrift erscheint oft Wochen nach der Sitzung. Sortiert man sie nach
// dem SITZUNGSDATUM, rutscht sie sofort ans Ende der Liste und ist damit genau
// dann unsichtbar, wenn sie neu ist. Maßgeblich ist das Freigabedatum.
describe("baueFeed mit spät veröffentlichtem Protokoll", () => {
  it("sortiert nach Veröffentlichung, nicht nach Sitzungstermin", () => {
    const feed = baueFeed({
      vorlagen: [vorlage({ id: "vorlage", freigabedatum: "2026-08-03" })],
      sitzungsdokumente: [
        {
          key: "protokoll",
          sitzungId: "s1",
          slug: "melle",
          stadt: "Melle",
          kommune: "Melle",
          gremium: "Ausschuss für Schule, Sport und Kultur",
          sitzungsdatum: "2026-06-11",
          freigabedatum: "2026-08-04",
          detailUrl: null,
          doktyp: "niederschrift",
          bucket: "protokoll",
          label: "Niederschrift",
          url: "https://gcs.example/melle/sitzungen/n1.pdf",
        },
      ],
    });
    expect(feed.map((e) => e.id)).toEqual(["protokoll", "vorlage"]);
    expect(feed[0].datum).toBe("2026-08-04");
    // Der Sitzungstermin geht dabei nicht verloren — er steht in der Kennung.
    expect(feed[0].kennung).toContain("11.06.2026");
    // Titel ist das GREMIUM, nicht das Dokumentlabel: „Niederschrift" steht
    // schon als Chip daneben und sagt allein nichts darüber, worum es geht.
    expect(feed[0].titel).toBe("Ausschuss für Schule, Sport und Kultur");
  });
});

// --- „Dein Gebiet" ---------------------------------------------------------

describe("gebietsUebersicht", () => {
  it("beschreibt das Gebiet als Auswahl aus allen Kommunen", () => {
    const g = gebietsUebersicht(
      ["Melle", "Musterstadt", "Belm"],
      new Set(["Belm", "Melle"])
    );
    expect(g.gewaehlt).toEqual(["Belm", "Melle"]);
    expect(g.gesamt).toBe(3);
    expect(g.text).toBe("2 von 3 Städten und Samtgemeinden");
    expect(g.namen).toEqual(["Belm", "Melle"]);
  });

  it("nennt bei voller Auswahl ausdrücklich alle Kommunen", () => {
    const g = gebietsUebersicht(["Melle", "Belm"], new Set(["Melle", "Belm"]));
    expect(g.text).toBe("alle 2 Städte und Samtgemeinden");
    // „alle 24" braucht keine Namensliste dahinter: die ersten drei, von
    // Ellipse abgeschnitten, sähen aus wie eine Auswahl.
    expect(g.namen).toEqual([]);
  });

  it("nennt bei „nie gewählt\" ebenfalls alle Kommunen", () => {
    expect(gebietsUebersicht(["Melle", "Belm"], null).text).toBe(
      "alle 2 Städte und Samtgemeinden"
    );
  });

  it("meldet die leere Auswahl als null von N", () => {
    expect(gebietsUebersicht(["Melle", "Belm"], new Set()).text).toBe(
      "0 von 2 Städten und Samtgemeinden"
    );
  });
});

// --- Wohin ein Feed-Eintrag führt ------------------------------------------

describe("feedZiel", () => {
  it("führt bei einer Vorlage auf ihre Detailseite, nicht ins rohe PDF", () => {
    const [e] = baueFeed({
      vorlagen: [vorlage({ id: "melle:15493" })],
      sitzungsdokumente: [],
    });
    expect(feedZiel(e)).toEqual({ href: "/vorlage/melle/15493", neuerTab: false });
  });

  it("führt bei einem Sitzungsdokument auf die Sitzung, nicht ins rohe PDF", () => {
    // Wichtig: die Sitzungs-Id steckt in `quellId`, nicht in `id` — `id` ist
    // hier die Dokument-URL.
    const [e] = baueFeed({ vorlagen: [], sitzungsdokumente: [sitzungsdok()] });
    expect(feedZiel(e)).toEqual({ href: "/sitzung/melle/4711", neuerTab: false });
  });

  it("fällt bei einer Alt-Id ohne Slug-Trennung auf den PDF-Weg zurück", () => {
    // Ein toter Titel wäre schlechter als der alte Weg ins PDF.
    const [e] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [sitzungsdok({ sitzungId: "4711" })],
    });
    expect(feedZiel(e)).toEqual({
      href: "/pdf?src=https%3A%2F%2Fgcs.example%2Fmelle%2Fsitzungen%2Fn1.pdf&nt=1",
      neuerTab: true,
    });
  });

  it("liefert gar kein Ziel, wenn auch das PDF fehlt", () => {
    const [e] = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [sitzungsdok({ sitzungId: "4711", url: "" })],
    });
    expect(feedZiel(e)).toBeNull();
  });
});

// --- Anstehende Sitzungen --------------------------------------------------

describe("anstehendeSitzungen", () => {
  const s = (id: string, datum: string, dokumente: string[] = []) => ({
    id,
    slug: "melle",
    stadt: "Melle",
    kommune: "Melle",
    gremium: `Gremium ${id}`,
    sitzungsdatum: datum,
    oeffentlich: 1,
    detail_url: null,
    dokumente: dokumente.map((doktyp) => ({
      doktyp,
      label: doktyp,
      status: null,
      freigabedatum: null,
      url: `https://gcs.example/${id}-${doktyp}.pdf`,
    })),
  });

  it("reicht die Anfangszeit durch, wo die Quelle sie hergibt", () => {
    // Die Uhrzeit ist die Angabe, nach der jemand seinen Tag plant. Sie steht
    // aber nur an Sitzungen, die über den Kalender-Lauf erfasst wurden —
    // fehlt sie, bleibt die Zeile beim reinen Datum.
    const [mit, ohne] = anstehendeSitzungen(
      [{ ...s("mit", "2026-08-12"), uhrzeit: "18:00" }, s("ohne", "2026-08-20")],
      "2026-08-07"
    );

    expect(mit.uhrzeit).toBe("18:00");
    expect(ohne.uhrzeit).toBeNull();
  });

  it("trägt, was der Kalendereintrag braucht: Ort, Status, Zahl und Stand der Punkte", () => {
    // Die Zeile bekommt einen „In Google Kalender eintragen"-Knopf. Die volle
    // Tagesordnung bleibt draussen (sie ginge je Zeile an jeden Besucher der
    // Startseite), die Zahl der Punkte reicht fuer den Eintrag.
    const [mit, ohne] = anstehendeSitzungen(
      [
        {
          ...s("mit", "2026-08-12"),
          ort: "Ratssaal",
          oeffentlich: 0,
          tops: [{}, {}, {}],
          tops_stand: "2026-08-01",
        },
        { ...s("ohne", "2026-08-20"), oeffentlich: null },
      ],
      "2026-08-07"
    );

    expect(mit).toMatchObject({ ort: "Ratssaal", oeffentlich: 0, topsAnzahl: 3, topsStand: "2026-08-01" });
    expect(ohne.oeffentlich).toBeNull();
    expect(ohne.topsAnzahl).toBe(0);
    expect("ort" in ohne).toBe(false);
    expect("topsStand" in ohne).toBe(false);
  });

  it("hängt die Vorschau aus der Einladung an, wo es eine gibt", () => {
    // Die Seitenspalte beantwortet „worum geht es da?" sonst erst nach dem
    // Klick. Eine Sitzung ohne Vorschau bekommt kein leeres Feld, sondern
    // gar keins — die Zeile sagt dann nichts statt etwas Leeres.
    const [mit, ohne] = anstehendeSitzungen(
      [s("mit", "2026-08-12", ["einladung"]), s("ohne", "2026-08-20")],
      "2026-08-07",
      6,
      { mit: "Es geht um das **freie WLAN** in der Innenstadt.", ohne: "   " }
    );

    expect(mit.vorschau).toBe("Es geht um das **freie WLAN** in der Innenstadt.");
    expect(ohne).not.toHaveProperty("vorschau");
  });

  it("zeigt nur künftige Termine, die nächsten zuerst", () => {
    const liste = anstehendeSitzungen(
      [s("vergangen", "2026-08-01"), s("spaeter", "2026-08-20"), s("bald", "2026-08-12")],
      "2026-08-07"
    );
    expect(liste.map((x) => x.id)).toEqual(["bald", "spaeter"]);
  });

  it("zählt eine Sitzung am heutigen Tag noch als anstehend", () => {
    expect(anstehendeSitzungen([s("heute", "2026-08-07")], "2026-08-07")).toHaveLength(1);
  });

  it("sagt, welche Unterlagen schon vorliegen", () => {
    const [erste] = anstehendeSitzungen([s("x", "2026-08-12", ["tagesordnung"])], "2026-08-07");
    expect(erste.unterlagen).toBe("Tagesordnung liegt vor");
  });

  it("sagt es auch, wenn noch nichts vorliegt", () => {
    const [erste] = anstehendeSitzungen([s("x", "2026-08-12")], "2026-08-07");
    expect(erste.unterlagen).toBe("noch keine Unterlagen");
  });

  // Der Filter in der Seitenspalte („nur mit Unterlagen") entscheidet an
  // diesem Feld. Es steht bewusst neben dem Satz `unterlagen` und nicht an
  // seiner Stelle: der Satz ist Anzeige, das Flag ist die Bedingung.
  it("kennzeichnet, ob überhaupt eine Unterlage vorliegt", () => {
    const [mit] = anstehendeSitzungen([s("x", "2026-08-12", ["tagesordnung"])], "2026-08-07");
    const [ohne] = anstehendeSitzungen([s("y", "2026-08-12")], "2026-08-07");
    expect(mit.hatUnterlagen).toBe(true);
    expect(ohne.hatUnterlagen).toBe(false);
  });

  // Sonst widerspräche der Satz dem Filter: die Zeile stünde unter „nur mit
  // Unterlagen" und behauptete daneben „noch keine Unterlagen".
  it("nennt auch eine Unterlage, für die es keinen eigenen Satz gibt", () => {
    const [erste] = anstehendeSitzungen([s("x", "2026-08-12", ["anlage"])], "2026-08-07");
    expect(erste.hatUnterlagen).toBe(true);
    expect(erste.unterlagen).toBe("Unterlagen liegen vor");
  });

  // Die Tagesordnung liegt bei den meisten anstehenden Sitzungen NICHT als PDF
  // vor, sondern als TOP-Liste auf der Sitzungsseite (`tops`). Gemessen am
  // Live-Index (19.08.2026): 24 von 297 anstehenden Sitzungen haben `tops`,
  // 17 davon ohne jedes Dokument. Ohne diese Regel stünde bei ihnen „noch
  // keine Unterlagen", obwohl die Tagesordnung da ist.
  it("wertet eine TOP-Liste ohne Dokument als Tagesordnung", () => {
    const roh = { ...s("x", "2026-08-12"), tops: [{ betreff: "TOP 1" }] };
    const [erste] = anstehendeSitzungen([roh], "2026-08-07");
    expect(erste.unterlagen).toBe("Tagesordnung liegt vor");
    expect(erste.hatUnterlagen).toBe(true);
  });

  // Der Wunsch aus der Redaktion: liegt die Tagesordnung vor, steht NUR das
  // da. Die Einladung ist daneben die schwächere Aussage („es wird getagt"),
  // die Tagesordnung die stärkere („darüber wird beraten").
  it("nennt bei Tagesordnung und Einladung nur die Tagesordnung", () => {
    const roh = { ...s("x", "2026-08-12", ["einladung"]), tops: [{ betreff: "TOP 1" }] };
    const [erste] = anstehendeSitzungen([roh], "2026-08-07");
    expect(erste.unterlagen).toBe("Tagesordnung liegt vor");
  });

  // `tops: []` heißt „nachgesehen, nichts gefunden" (s. Sitzung.tops) — das
  // ist keine Tagesordnung und darf die Zeile nicht füllen.
  it("wertet eine leere TOP-Liste nicht als Tagesordnung", () => {
    const roh = { ...s("x", "2026-08-12"), tops: [] };
    const [erste] = anstehendeSitzungen([roh], "2026-08-07");
    expect(erste.unterlagen).toBe("noch keine Unterlagen");
    expect(erste.hatUnterlagen).toBe(false);
  });

  it("zählt einen angekündigten Eintrag ohne Datei nicht als Unterlage", () => {
    const roh = s("x", "2026-08-12", ["tagesordnung"]);
    roh.dokumente[0].url = "";
    const [erste] = anstehendeSitzungen([roh], "2026-08-07");
    expect(erste.hatUnterlagen).toBe(false);
    expect(erste.unterlagen).toBe("noch keine Unterlagen");
  });
});

// --- Themen-Abos der Seitenspalte -----------------------------------------

describe("eigeneThemenAbos", () => {
  const abo = (over: Record<string, unknown> = {}) => ({
    id: "a1",
    typ: "thema",
    beispiel: false,
    aktiv: true,
    person: null,
    ...over,
  });

  it("lässt die eigenen, laufenden Themen-Abos durch", () => {
    expect(eigeneThemenAbos([abo({ id: "x" })]).map((a) => a.id)).toEqual(["x"]);
  });

  it("lässt das kuratierte Beispiel-Abo des Dienstes weg", () => {
    // Der Dienst liefert es JEDEM mit. Unter der Überschrift „Deine Themen"
    // wäre es eine falsche Behauptung — und der Leerzustand („Noch kein Thema
    // im Blick") wäre damit unerreichbar.
    expect(eigeneThemenAbos([abo({ beispiel: true })])).toEqual([]);
  });

  it("lässt ein abbestelltes Abo weg", () => {
    // Abbestellen ist ein Soft-Delete: der Eintrag bleibt in der Antwort.
    expect(eigeneThemenAbos([abo({ aktiv: false })])).toEqual([]);
  });

  it("lässt Gremien- und Sitzungs-Abos weg, sie sind keine Themen", () => {
    expect(eigeneThemenAbos([abo({ typ: "gremium" }), abo({ typ: "sitzung" })])).toEqual([]);
  });

  it("lässt das Storyalarm-Abo weg, es ist kein Thema", () => {
    expect(eigeneThemenAbos([abo({ typ: "storyalarm" })])).toEqual([]);
  });

  it("lässt Personen-Abos weg — die haben eine eigene Karte", () => {
    expect(eigeneThemenAbos([abo({ typ: "person", person: { person_id: "p1" } })])).toEqual([]);
  });
});

// --- Aufklappen in der Seitenspalte ---------------------------------------

describe("ausschnitt", () => {
  const drei = ["a", "b", "c"];

  it("zeigt eine kurze Liste vollständig und bietet nichts zum Aufklappen an", () => {
    const a = ausschnitt(drei, false, 3);
    expect(a.sichtbar).toEqual(drei);
    expect(a.versteckt).toBe(0);
  });

  it("kürzt eine lange Liste auf den Deckel und zählt den Rest", () => {
    const a = ausschnitt([...drei, "d", "e"], false, 3);
    expect(a.sichtbar).toEqual(drei);
    expect(a.versteckt).toBe(2);
  });

  it("zeigt aufgeklappt alles, nennt aber weiter die Zahl zum Zuklappen", () => {
    const a = ausschnitt([...drei, "d", "e"], true, 3);
    expect(a.sichtbar).toHaveLength(5);
    expect(a.versteckt).toBe(2);
  });
});

describe("stundeInBerlin", () => {
  it("liest die Stunde in der Zeitzone der Redaktion, nicht in UTC", () => {
    // 10:45 UTC im Sommer = 12:45 in Osnabrück.
    expect(stundeInBerlin(new Date("2026-08-07T10:45:00Z"))).toBe(12);
  });

  it("liefert eine ZAHL, keinen formatierten Text", () => {
    // Intl gibt in de-DE „12 Uhr" zurück; ein naives Number() daraus ist NaN,
    // und jeder Vergleich damit ist false — die Begrüßung landete dann immer
    // im letzten Zweig („Guten Abend", auch mittags).
    const s = stundeInBerlin(new Date("2026-08-07T10:45:00Z"));
    expect(Number.isNaN(s)).toBe(false);
    expect(begruessung(s)).toBe("Guten Tag");
  });

  it("kommt mit Mitternacht zurecht", () => {
    expect(stundeInBerlin(new Date("2026-01-15T23:30:00Z"))).toBe(0);
  });
});

describe("gebiet mit Gemeinde-Aufschlüsselung", () => {
  const mitglieder = (top: string) =>
    top === "Samtgemeinde Lindental"
      ? ["Samtgemeinde Lindental", "Stadt Eichendorf", "Gemeinde Probehain"]
      : [];

  it("zählt eine teilweise gewählte Samtgemeinde als dabei und sagt es dazu", () => {
    const g = gebietsUebersicht(
      ["Melle", "Samtgemeinde Lindental"],
      new Set([
        "Melle",
        gemeindeSchluessel("Samtgemeinde Lindental"),
        gemeindeSchluessel("Gemeinde Probehain"),
      ]),
      mitglieder
    );
    expect(g.gewaehlt).toEqual(["Melle", "Samtgemeinde Lindental (teilweise)"]);
    expect(g.text).toBe("alle 2 Städte und Samtgemeinden, davon 1 teilweise");
    // Bei voller Auswahl bleibt nur die Angabe, WELCHE nur teilweise drin ist.
    expect(g.namen).toEqual(["Samtgemeinde Lindental (teilweise)"]);
  });

  it("lässt eine komplett per Gemeinden geleerte Samtgemeinde raus", () => {
    const g = gebietsUebersicht(
      ["Melle", "Samtgemeinde Lindental"],
      new Set(["Melle"]),
      mitglieder
    );
    expect(g.gewaehlt).toEqual(["Melle"]);
    expect(g.text).toBe("1 von 2 Städten und Samtgemeinden");
  });
});

describe("kartenZustand", () => {
  it("meldet den Ladezustand, solange die Abos noch nicht da sind — nicht Leere", () => {
    // Der Fehler, den das verhindert: /heute zeigte einem Redakteur mit drei
    // Themen „Noch kein Thema im Blick", solange GET /abos lief. Mit der warmen
    // Instanz waren das 0,1 s und fiel nicht auf; seit scale-to-zero sind es
    // bei einem Kaltstart ~2,5 s, und der Satz ist lang genug zu glauben.
    expect(kartenZustand(null, [], true)).toBe("laedt");
  });

  it("meldet Leere erst, wenn die Abos geladen und wirklich leer sind", () => {
    expect(kartenZustand([], [], true)).toBe("leer");
  });

  it("zeigt keinen Ladezustand, wenn gar nicht geladen wird", () => {
    // Ohne Anmeldung (und ohne konfigurierten Dienst) fragt /heute den
    // Abo-Dienst nie. `abos` bleibt dann für immer null. Ohne dieses Wissen
    // stünde in der Karte ewig „Themen werden geladen …" — schlimmer als der
    // Leerzustand, den der Fix eigentlich beheben sollte.
    expect(kartenZustand(null, [], false)).toBe("leer");
  });

  it("entscheidet je Karte: geladene Quelle, aber diese Karte hat nichts", () => {
    // Beide Karten auf /heute teilen sich EINE Quelle. Wer nur Personen
    // beobachtet, hat eine gefüllte Quelle und trotzdem eine leere
    // Themen-Karte — das ist echte Leere, kein Ladezustand.
    expect(kartenZustand([{ id: "person-abo" }], [], true)).toBe("leer");
    expect(kartenZustand([{ id: "a" }], [{ id: "a" }], true)).toBe("gefuellt");
  });
});

describe("abosWerdenGeladen", () => {
  it("lädt, solange die Anmeldung noch nicht feststeht", () => {
    // Der Fehler, den das verhindert: vor /api/auth/me ist `session` null.
    // Die Karten zeigten dann kurz den langen Leerzustand, sprangen auf die
    // einzeilige Ladezeile und wieder zurück: ein Flackern, das die Karten
    // darunter zweimal verschob (CLS, PostHog 2026-10-01).
    expect(
      abosWerdenGeladen({ dienstKonfiguriert: true, profilGeladen: false, email: null })
    ).toBe(true);
  });

  it("lädt mit Anmeldung", () => {
    expect(
      abosWerdenGeladen({ dienstKonfiguriert: true, profilGeladen: true, email: "a@b.de" })
    ).toBe(true);
  });

  it("lädt nicht, wenn feststeht, dass niemand angemeldet ist", () => {
    // Sonst bliebe die Karte für immer im Ladezustand (s. kartenZustand).
    expect(
      abosWerdenGeladen({ dienstKonfiguriert: true, profilGeladen: true, email: null })
    ).toBe(false);
  });

  it("lädt nie ohne konfigurierten Dienst", () => {
    expect(
      abosWerdenGeladen({ dienstKonfiguriert: false, profilGeladen: false, email: null })
    ).toBe(false);
  });
});

describe("Protokollauszüge im Heute-Feed", () => {
  it("kommen nicht in den Feed", () => {
    // Eine einzige Ratssitzung kann Dutzende Auszüge mitbringen, alle
    // am selben Tag freigegeben und alle mit demselben Gremium als Titel — sie
    // würden den 40er-Feed komplett fluten und alles andere verdrängen. Der
    // Beschluss erreicht die Redaktion über die neu erzeugte
    // Kurzzusammenfassung der Vorlage, die ohnehin im Feed steht; auffindbar
    // bleiben die Auszüge über Explorer-Pille, Sitzungsseite und Volltext.
    const feed = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [
        sitzungsdok({ bucket: "protokollauszug", doktyp: "protokollauszug" }),
        sitzungsdok({ sitzungId: "4712", url: "https://x/p.pdf" }),
      ],
    });
    expect(feed.map((e) => e.art)).toEqual(["sitzungsdokument"]);
    expect(feed[0].quellId).toBe("4712");
  });
});

// ---------------------------------------------------------------------------
describe("Doktyp-Etikett im Feed", () => {
  it("nennt bei einem unbekannten Doktyp das RIS-Label statt „Sonstige“", () => {
    // Der Feed hatte bisher eine eigene, dritte Fassung dieser Regel und zeigte
    // hier das generische „Sonstige“, während die Karten im Explorer und im
    // Personen-Dossier das aussagekräftigere RIS-Label nennen. Alle drei laufen
    // jetzt über treffer-gruppen.dokumentLabel.
    const eintraege = baueFeed({
      vorlagen: [],
      sitzungsdokumente: [
        sitzungsdok({ bucket: "sonstige", doktyp: "anlage", label: "Anlage 2 Lageplan" }),
      ],
    });
    expect(eintraege.map((e) => e.doktyp)).toEqual(["Anlage 2 Lageplan"]);
  });

  it("nennt die Vorlagenart, sonst schlicht „Vorlage“", () => {
    const eintraege = baueFeed({
      vorlagen: [
        vorlage({ id: "a", vorlagenart: "Antrag" }),
        vorlage({ id: "b", vorlagenart: null }),
      ],
      sitzungsdokumente: [],
    });
    expect(eintraege.map((e) => e.doktyp).sort()).toEqual(["Antrag", "Vorlage"]);
  });
});
