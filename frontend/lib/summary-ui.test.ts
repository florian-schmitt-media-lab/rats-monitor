import { describe, it, expect } from "vitest";
import {
  deuteErstellungsFehler,
  neuErstellbar,
  shouldShowRegenPanel,
  summaryAnsicht,
  zusammenfassungsDoc,
} from "./summary-ui";

describe("shouldShowRegenPanel", () => {
  it("zeigt das Panel nicht, solange der Nutzer es nicht aufgeklappt hat", () => {
    expect(shouldShowRegenPanel(false, null)).toBe(false);
  });

  it("zeigt das Panel, wenn der Nutzer es aufgeklappt hat", () => {
    expect(shouldShowRegenPanel(true, null)).toBe(true);
  });

  // Der wichtigste Fall: die Fehlermeldung lebt IM Panel. Waere das Panel zu,
  // scheiterte die Regenerierung fuer den Nutzer voellig unsichtbar.
  it("haelt das Panel bei einem Fehler offen, auch wenn es zugeklappt waere", () => {
    expect(shouldShowRegenPanel(false, "Fehler 500")).toBe(true);
  });

  it("behandelt einen leeren Fehlerstring nicht als Fehler", () => {
    expect(shouldShowRegenPanel(false, "")).toBe(false);
  });
});

describe("summaryAnsicht einer Sitzung", () => {
  it("zeigt den Text", () => {
    expect(
      summaryAnsicht({ id: "melle:7", kurzzusammenfassung: "Worum es geht.", art: "sitzung" },
        ["Beschlussvorlage"], true)
    ).toBe("text");
  });

  // Anders als bei einer Archiv-Vorlage gibt es für eine Sitzung ohne Vorschau
  // nichts auf Zuruf zu erzeugen: der stündliche Lauf deckt das Fenster ab,
  // und ohne bestehenden Eintrag kennt die Route den Fingerprint nicht, den
  // der nächste Lauf gegenprüft.
  it("bietet ohne Vorschau nichts an", () => {
    expect(
      summaryAnsicht({ id: "melle:7", kurzzusammenfassung: "", art: "sitzung" },
        ["Beschlussvorlage"], true)
    ).toBe("nichts");
  });
});

describe("zusammenfassungsDoc", () => {
  it("gibt Id und Text einer Vorlage zurück", () => {
    expect(
      zusammenfassungsDoc({
        art: "vorlage",
        quellId: "melle:1",
        zusammenfassung: "Der Rat beschließt **den Bebauungsplan**.",
      })
    ).toEqual({ id: "melle:1", kurzzusammenfassung: "Der Rat beschließt **den Bebauungsplan**." });
  });

  it("reicht die Vorlagenart mit, damit Neu-Erstellen den Prompt prüfen kann", () => {
    expect(
      zusammenfassungsDoc({
        art: "vorlage",
        quellId: "beispielweide:1",
        vorlagenart: "Sitzungsvorlage",
        zusammenfassung: "Die Fraktion fordert **Bremsschwellen**.",
      })
    ).toEqual({
      id: "beispielweide:1",
      kurzzusammenfassung: "Die Fraktion fordert **Bremsschwellen**.",
      vorlagenart: "Sitzungsvorlage",
    });
  });

  // Der Fall, den man leicht falsch macht: Bei Sitzungsdokumenten ist quellId
  // die SITZUNGS-Id, nicht die Vorlage-Id. Ein Regenerate darf deshalb nicht
  // auf /api/regenerate-summary laufen — dafür trägt das Dokument `art`.
  it("markiert ein Sitzungsdokument als Sitzung, statt es zu verwerfen", () => {
    expect(
      zusammenfassungsDoc({
        art: "sitzungsdokument",
        quellId: "melle:sitzung-7",
        zusammenfassung: "Text",
      })
    ).toEqual({ id: "melle:sitzung-7", kurzzusammenfassung: "Text", art: "sitzung" });
  });

  it("lässt eine Vorlage ohne `art` — das ist der Normalfall", () => {
    const doc = zusammenfassungsDoc({ art: "vorlage", quellId: "melle:1", zusammenfassung: "T" });
    expect(doc?.art).toBeUndefined();
  });

  it("gibt ohne Zusammenfassung nichts zurück", () => {
    expect(zusammenfassungsDoc({ art: "vorlage", quellId: "melle:1" })).toBeNull();
    expect(
      zusammenfassungsDoc({ art: "vorlage", quellId: "melle:1", zusammenfassung: null })
    ).toBeNull();
  });

  it("behandelt reinen Leerraum wie keine Zusammenfassung", () => {
    expect(
      zusammenfassungsDoc({ art: "vorlage", quellId: "melle:1", zusammenfassung: "   \n" })
    ).toBeNull();
  });
});

describe("summaryAnsicht", () => {
  const ARTEN = ["Antrag", "Beschlussvorlage", "Änderungsantrag"];

  it("zeigt den Text, sobald einer da ist", () => {
    expect(
      summaryAnsicht({ id: "os:1", kurzzusammenfassung: "Text", vorlagenart: "Antrag" }, ARTEN, true)
    ).toBe("text");
  });

  // Eine bestehende Zusammenfassung wird IMMER gezeigt, auch wenn ihre Art
  // inzwischen aus PROMPTS geflogen waere. Die Arten-Liste entscheidet nur,
  // ob man eine NEUE erzeugen darf.
  it("zeigt den Text auch bei einer Art ohne Prompt", () => {
    expect(
      summaryAnsicht(
        { id: "os:1", kurzzusammenfassung: "Text", vorlagenart: "Mitteilungsvorlage" },
        ARTEN,
        true
      )
    ).toBe("text");
  });

  it("bietet das Erstellen an, wenn Text fehlt und die Art einen Prompt hat", () => {
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "Antrag" }, ARTEN, true)).toBe("erstellbar");
  });

  it("behandelt reinen Leerraum wie keinen Text", () => {
    expect(
      summaryAnsicht({ id: "os:1", kurzzusammenfassung: "  \n ", vorlagenart: "Antrag" }, ARTEN, true)
    ).toBe("erstellbar");
  });

  // Vorgabe: fuer Arten ohne registrierten Prompt erscheint gar nichts, statt
  // eines Knopfs, der am Server in einen 400er liefe.
  it("zeigt für eine Vorlagenart ohne Prompt nichts", () => {
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "Mitteilungsvorlage" }, ARTEN, true)).toBe(
      "nichts"
    );
  });

  it("zeigt ohne Anmeldung nichts", () => {
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "Antrag" }, ARTEN, false)).toBe("nichts");
  });

  // Heute-Feed und Sitzungsseite reichen keine Vorlagenart durch; dort bleibt
  // es beim bisherigen Verhalten (Zusammenfassung anzeigen oder nichts).
  it("zeigt ohne Vorlagenart nichts", () => {
    expect(summaryAnsicht({ id: "os:1" }, ARTEN, true)).toBe("nichts");
  });

  // Vor dem Login-Check sind Anmeldung und Artenliste noch die Vorbelegung.
  // Der Knopf kam dann erst nach /api/auth/me dazu und schob alles darunter
  // nach unten (Layout Shift, gemessen 2026-10-01). Bis dahin hält die
  // Sektion den Platz frei.
  it("hält vor dem Login-Check den Platz des Knopfs frei", () => {
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "Antrag" }, [], false, false)).toBe(
      "vorbehalt"
    );
  });

  it("hält ohne Vorlagenart, bei Sitzungen und mit Text keinen Platz frei", () => {
    expect(summaryAnsicht({ id: "os:1" }, [], false, false)).toBe("nichts");
    expect(summaryAnsicht({ id: "melle:7", art: "sitzung" }, [], false, false)).toBe("nichts");
    expect(
      summaryAnsicht({ id: "os:1", kurzzusammenfassung: "Text", vorlagenart: "Antrag" }, [], false, false)
    ).toBe("text");
  });

  // Faellt das Prompt-Artefakt aus, ist die Liste leer -> lieber schweigen.
  it("zeigt bei leerer Artenliste nichts", () => {
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "Antrag" }, [], true)).toBe("nichts");
  });

  // Spiegel von summary_prompt.prompt_for: dort wird die Art getrimmt und dann
  // exakt nachgeschlagen (PROMPTS.get) — also auch hier case-sensitiv.
  it("trimmt die Vorlagenart, unterscheidet aber Groß- und Kleinschreibung", () => {
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "  Antrag " }, ARTEN, true)).toBe("erstellbar");
    expect(summaryAnsicht({ id: "os:1", vorlagenart: "antrag" }, ARTEN, true)).toBe("nichts");
  });
});

describe("deuteErstellungsFehler", () => {
  // Ein gescanntes PDF ohne Texterkennung bekommt auch beim zehnten Klick
  // keinen Volltext. Der Knopf muss deshalb verschwinden statt zum Nachklicken
  // einzuladen — sonst kostet jeder Versuch einen Rate-Limit-Slot.
  it("erkennt den fehlenden Volltext als dauerhaft und nimmt den Servertext", () => {
    expect(
      deuteErstellungsFehler(404, { error: "Kein maschinenlesbarer Text", code: "kein_volltext" })
    ).toEqual({ dauerhaft: true, text: "Kein maschinenlesbarer Text" });
  });

  it("behandelt ein erreichtes Limit als vorübergehend", () => {
    expect(deuteErstellungsFehler(429, { error: "Limit erreicht, bitte in 12 Min." })).toEqual({
      dauerhaft: false,
      text: "Limit erreicht, bitte in 12 Min.",
    });
  });

  it("fällt ohne lesbaren Body auf den Statuscode zurück", () => {
    expect(deuteErstellungsFehler(500, null)).toEqual({ dauerhaft: false, text: "Fehler 500" });
  });

  // Ein 404 ohne den Code ist etwas anderes (Vorlage weg, kein Dokument) und
  // darf den Knopf nicht dauerhaft entfernen.
  it("hält einen 404 ohne den Code für vorübergehend", () => {
    expect(deuteErstellungsFehler(404, { error: "Vorlage nicht gefunden" })).toEqual({
      dauerhaft: false,
      text: "Vorlage nicht gefunden",
    });
  });
});

describe("neuErstellbar", () => {
  const ARTEN = ["Antrag", "Beschlussvorlage"];

  it("bietet Neu-Erstellen für eine Art mit Prompt an", () => {
    expect(neuErstellbar("Antrag", ARTEN)).toBe(true);
  });

  // Eine Art ohne Prompt im Artefakt (z. B. Personalvorlage) liefe in der
  // Route auf einen 400er: kein toter Knopf.
  it("verweigert es für eine bekannte Art ohne Prompt", () => {
    expect(neuErstellbar(" Personalvorlage ", ARTEN)).toBe(false);
  });

  // Heute-Feed und Sitzungsseite reichen keine Vorlagenart durch, und ein
  // noch nicht geladenes Artefakt ist keine Aussage: dann bleibt es beim
  // bisherigen Verhalten.
  it("bleibt ohne Vorlagenart oder ohne Artenliste beim Anbieten", () => {
    expect(neuErstellbar(undefined, ARTEN)).toBe(true);
    expect(neuErstellbar("Personalvorlage", [])).toBe(true);
    expect(neuErstellbar("Personalvorlage", undefined)).toBe(true);
  });
});

describe("deuteErstellungsFehler bei fehlendem Prompt", () => {
  it("behandelt eine Art ohne Prompt als dauerhaft", () => {
    expect(
      deuteErstellungsFehler(400, { error: "Kein Prompt", code: "kein_prompt" }),
    ).toEqual({ dauerhaft: true, text: "Kein Prompt" });
  });
});
