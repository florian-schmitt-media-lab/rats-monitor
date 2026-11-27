#!/usr/bin/env python3
"""Backfill/Refresh: schreibt data/gremien.json aus der lokalen DB nach S3.

Die Web-App liest die Gremien-Stammdaten aus dieser einen aggregierten Datei.
Stammdaten aendern sich selten -> dieses Skript laeuft NICHT stuendlich, sondern
als separater Refresh (nach einem scrape_stammdaten.py-Lauf).

  ./.venv/bin/python scrape_stammdaten.py --all
  ./.venv/bin/python build_gremien_index.py
"""
import s3gremien
import s3util
import scrape_stammdaten
import store


def baue(conn) -> dict:
    """Der Index-Inhalt aus einer offenen DB — ohne S3, damit testbar.

    Der Resolver muss hier mit: er entscheidet, ob eine Kommune als „RIS fuehrt
    keine Fraktionen" gekennzeichnet wird (Hilter a.T.W.). Ohne ihn waere die
    Kennzeichnung gebaut und wirkungslos.
    """
    return s3gremien.build_from_db(
        conn, weist_fraktionen_aus=scrape_stammdaten.weist_fraktionen_aus)


def main():
    conn = store.connect()
    store.init_db(conn)
    data = baue(conn)
    conn.close()
    s3 = s3util.get_client()
    n = s3gremien.write_index(s3, data)
    slugs = sorted(data)
    print(f"{s3gremien.GREMIEN_KEY} geschrieben: {n} Gremien, "
          f"{len(slugs)} Kommunen ({', '.join(slugs)})")


if __name__ == "__main__":
    main()
