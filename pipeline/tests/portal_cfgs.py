"""Synthetische Test-Konfigurationen für Portale, die nicht in den Registries stehen.

Die Adapter beherrschen Eigenheiten (Mandanten, Masken-Suffix,
Kommunen-Zuordnung), die keine der eingetragenen Kommunen braucht. Diese cfgs
geben den Tests erfundene Portale, an denen sie geprüft werden. Hosts, Orte und
Personen sind erfunden; kein Test ruft damit ein Portal ab.

`einsetzen(monkeypatch, adapter)` trägt die cfgs einer Familie für die Dauer
eines Tests in die Registry ein, `cfg(slug)` liefert eine einzelne cfg.
"""
import copy

# SessionNet: erfundene Testportale.
SESSION = {'sessiond': {'slug': 'sessiond',
              'stadt': 'Amt Lindenmark',
              'base': 'https://session-d.example.org/sessiond/bi/',
              'timeout': 180,
              'mandanten_iterieren': True,
              'mandanten': {'Musterhöft': 'Gemeinde Musterhöft',
                            'Probedorf': 'Gemeinde Probedorf',
                            'Modellstedt': 'Gemeinde Modellstedt',
                            'Musterbek': 'Gemeinde Musterbek',
                            'Probelund': 'Gemeinde Probelund',
                            'Beispielhügel': 'Gemeinde Beispielhügel',
                            'Musterheide': 'Gemeinde Musterheide',
                            'Beispielholm': 'Gemeinde Beispielholm',
                            'Musterklint': 'Gemeinde Musterklint',
                            'Modellum': 'Gemeinde Modellum',
                            'Beispielwerder': 'Gemeinde Beispielwerder',
                            'Probemünde': 'Stadt Probemünde'}},
 'sessione': {'slug': 'sessione',
              'stadt': 'Stadt Musterburg',
              'base': 'https://session-e.example.org/sessione/bi/'},
 'sessionf': {'slug': 'sessionf',
              'stadt': 'Amt Probeau',
              'base': 'https://session-f.example.org/sessionf/bi/',
              'timeout': 180,
              'mandanten_iterieren': True},
 'sessiong': {'slug': 'sessiong',
              'stadt': 'Amt Probeinsel',
              'base': 'https://session-g.example.org/sessionnet/bi/',
              'ext': 'php',
              'timeout': 180,
              'mandanten_iterieren': True,
              'fraktionen_im_ris': False},
 # Die folgenden liegen ohne `/bi/` direkt unter der Root.
 'sessionj': {'slug': 'sessionj',
              'stadt': 'Kornbach-Roggenfeld',
              'base': 'https://session-j.example.org/'},
 'sessionk': {'slug': 'sessionk',
              'stadt': 'Stadt Probesand',
              'base': 'https://session-k.example.org/'},
 'sessionl': {'slug': 'sessionl',
              'stadt': 'Stadt Beispielburg',
              'base': 'https://session-l.example.org/'},
 'sessionm': {'slug': 'sessionm',
              'stadt': 'Landkreis Beispielkreis',
              'base': 'https://session-m.example.org/'},
 'sessionn': {'slug': 'sessionn',
              'stadt': 'Gemeinde Modellhausen',
              'base': 'https://session-n.example.org/'}}

OPARL = {'oparla': {'slug': 'oparla',
                'stadt': 'Musterstadt',
                'quelle': 'oparl',
                'base': 'https://oparl-a.example.org/oparl/',
                'body': 'https://oparl-a.example.org/oparl/bodies/1000001/',
                'endpoints': {'organizations': 'organizations',
                              'papers': 'papers',
                              'meetings': 'meetings',
                              'persons': 'persons'},
                'meeting_detail': 'https://oparl-a.example.org/oparl/meetings/',
                'page_size': 100,
                'ergebnis_am_top': True,
                'kiosk': True},
 'oparlb': {'slug': 'oparlb',
                 'stadt': 'Beispielhausen',
                 'quelle': 'oparl',
                 'base': 'https://oparl-b.example.org/webservice/oparl/v1.1/',
                 'body': 'https://oparl-b.example.org/webservice/oparl/v1.1/body/1/',
                 'endpoints': {'organizations': 'organization',
                               'papers': 'paper',
                               'meetings': 'meeting',
                               'persons': 'person'},
                 'meeting_detail': 'https://oparl-b.example.org/webservice/oparl/v1.1/body/1/meeting/',
                 'page_size': None,
                 'ergebnis_am_top': True}}

# ALLRIS classic: erfundene Testportale.
ALLRIS = {'allrisa': {'slug': 'allrisa',
             'stadt': 'Stadt Lindenfeld',
             'base': 'https://allris-a.example.org/bi-r/',
             'sitzungen_quelle': 'ics',
             'kalender_maske': 'si010_r'},
 'allrisc': {'slug': 'allrisc',
             'stadt': 'Amt Eichenwalde',
             'base': 'https://allris-c.example.org/bi/',
             'maske_suffix': '',
             'sitzungen_quelle': 'ics',
             'kalender_maske': 'si010_c',
             'kommune_namen': ('Gemeinde Haferkoog',
                               'Gemeinde Moosdorf',
                               'Gemeinde Groß Mohnbüll',
                               'Gemeinde Heideloh',
                               'Gemeinde Lupinenau',
                               'Gemeinde Distelkamp',
                               'Gemeinde Kleefleth'),
             'amtseigen': ('Grundschule Haferkoog',)},
 'allrisd': {'slug': 'allrisd',
             'stadt': 'Stadt Kirschfeld',
             'base': 'https://allris-d.example.org/bi/',
             'sitzungen_quelle': 'ics',
             'kalender_maske': 'si010_r'},
 'allrise': {'slug': 'allrise',
             'stadt': 'Amt Erlengrund',
             'base': 'https://allris-e.example.org/bi2/',
             'maske_suffix': '',
             'sitzungen_quelle': 'ics',
             'kalender_maske': 'si010_j',
             'kommune_namen': ('Gemeinde Erlengrund',
                               'Gemeinde Nesselhude',
                               'Gemeinde Quendelloh',
                               'Gemeinde Erlenwiese',
                               'Gemeinde Seggenmoor',
                               'Gemeinde Binsendorf',
                               'Gemeinde Rainfarnfleth',
                               'Gemeinde Moosrade')}}

REGISAFE = {'regisafea': {'slug': 'regisafea',
                  'stadt': 'Musterstadt',
                  'base': 'https://regisafe-a.example.org/web/ratsinformation/'},
 'regisafeb': {'slug': 'regisafeb',
          'ohne_pdf_block': True,
           'stadt': 'Amt Musterfurt',
           'base': 'https://regisafe-b.example.org/web/ratsinformation/',
           'kommune_stil': 'dienststelle'},
 'regisafec': {'slug': 'regisafec',
                'ohne_pdf_block': True,
                 'stadt': 'Amt Beispielmarsch',
                 'fraktionen_im_ris': False,
                 'base': 'https://regisafe-c.example.org/web/ratsinformation/',
                 'kommune_stil': 'nummer',
                 'kommune_nummern': {'41': 'Gemeinde Musterbüll',
                                     '42': 'Gemeinde Musterkoog',
                                     '43': 'Gemeinde Beispielmoor',
                                     '44': 'Gemeinde Testwarf',
                                     '45': 'Stadt Modellmoor',
                                     '46': 'Gemeinde Probehörn',
                                     '47': 'Gemeinde Probeau',
                                     '48': 'Gemeinde Testau',
                                     '49': 'Gemeinde Modellkoog'}},
 'regisafed': {'slug': 'regisafed',
          'ohne_pdf_block': True,
           'stadt': 'Amt Probeland',
           'fraktionen_im_ris': False,
           'base': 'https://regisafe-d.example.org/web/guest/',
           'kommune_stil': 'suffix',
           'kommune_namen': ('Gemeinde Testdorf',
                             'Gemeinde Musterlund',
                             'Gemeinde Nord-Beispielau',
                             'Gemeinde Teststedt',
                             'Gemeinde Probeland',
                             'Gemeinde Modellkuhle',
                             'Gemeinde Süd-Beispielau',
                             'Gemeinde Nordmodell')},
 'regisafee': {'slug': 'regisafee',
                'stadt': 'Gemeinde Musterwald',
                'base': 'https://regisafe-e.example.org/web/ratsinformation/',
                'vorlagenart_karte': {'Sitzungsvorlage': 'Beschlussvorlage'},
                'gremium_kuerzel': {'GR': 'Gemeinderat',
                                    'VA': 'Verwaltungsausschuss',
                                    'JKS': 'Ausschuss für Jugend, Kultur und Sport',
                                    'PLU': 'Ausschuss für Planung, Landwirtschaft und '
                                           'Umwelt',
                                    'HFO': 'Ausschuss für Haushalt, Feuerwehr und '
                                           'Ordnung'}},
 'regisafef': {'slug': 'regisafef',
          'stadt': 'Samtgemeinde Musterbrunn',
          'base': 'https://regisafe-f.example.org/web/guest/',
          'kommune_stil': 'dienststelle',
          'vorlagenart_karte': {'Sitzungsvorlage': 'Beschlussvorlage'}}}

# ALLRIS net: erfundene Testportale.
ALLRISNET = {'allrisneta': {'slug': 'allrisneta',
                'stadt': 'Amt Ahornbach',
                'base': 'https://allrisnet-a.example.org/public/'},
 'allrisnetb': {'slug': 'allrisnetb',
                'stadt': 'Amt Weidenbruch',
                'base': 'https://allrisnet-b.example.org/public/',
                'kommune_namen': ('Gemeinde Heidehagen',
                                  'Gemeinde Wegerichau',
                                  'Gemeinde Farnbek',
                                  'Gemeinde Reetwisch',
                                  'Gemeinde Mooswisch',
                                  'Gemeinde Beifußkoog',
                                  'Gemeinde Schilfstedt')},
 'allrisnetc': {'slug': 'allrisnetc',
                'stadt': 'Amt Rosenhagen-Land',
                'base': 'https://allrisnet-c.example.org/public/'},
 'allrisnetd': {'slug': 'allrisnetd',
                'stadt': 'Verwaltungsgemeinschaft Fliederstedt',
                'kommune_default': 'Stadt Fliederstedt',
                'base': 'https://allrisnet-d.example.org/public/',
                'kommune_namen': ('Gemeinde Hafermoor',
                                  'Gemeinde Rapsdorf',
                                  'Gemeinde Kressenbek',
                                  'Gemeinde Mohnhude',
                                  'Gemeinde Lupinenloh',
                                  'Gemeinde Wickenhagen')},
 'allrisnete': {'slug': 'allrisnete',
                'stadt': 'Verwaltungsgemeinschaft Tulpenau-Nelkenfeld',
                'kommune_default': 'Amt Nelkenfeld',
                'base': 'https://allrisnet-e.example.org/public/',
                'kommune_namen': ('Gemeinde Salbeikamp',
                                  'Gemeinde Thymianbüll',
                                  'Stadt Tulpenau',
                                  'Gemeinde Minzrade',
                                  'Gemeinde Moosbrand-Nelkenfeld',
                                  'Gemeinde Borretschau')},
 'allrisnetf': {'slug': 'allrisnetf',
                'stadt': 'Kreis Eschental',
                'base': 'https://allrisnet-f.example.org/public/'},
 'allrisnetg': {'slug': 'allrisnetg',
                'stadt': 'Gemeinde Pappelwiese',
                'base': 'https://allrisnet-g.example.org/public/',
                'vorlagen_ueber': 'tagesordnung'},
 'allrisneth': {'slug': 'allrisneth',
                'stadt': 'Stadt Rosenhagen',
                'base': 'https://allrisnet-h.example.org/public/'},
 'allrisnetj': {'slug': 'allrisnetj',
                'stadt': 'Stadt Birkenhain',
                'base': 'https://allrisnet-j.example.org/public/',
                'min_abstand': 3.0},
 'allrisnetk': {'slug': 'allrisnetk',
                'stadt': 'Stadt Mistelhain',
                'base': 'https://allrisnet-k.example.org/public/'},
 'allrisnetl': {'slug': 'allrisnetl',
                'stadt': 'Amt Rotdornau',
                'base': 'https://allrisnet-l.example.org/public/',
                'kommune_namen': ('Gemeinde Binsenrade',
                                  'Gemeinde Nesselbüll',
                                  'Gemeinde Quendelau',
                                  'Gemeinde Heidehude',
                                  'Gemeinde Farnfeld',
                                  'Stadt Rotdorn',
                                  'Gemeinde Sankt Distelmoor',
                                  'Gemeinde Kleedorf',
                                  'Gemeinde Moosstedt',
                                  'Gemeinde Rapsfleth',
                                  'Gemeinde Mohnloh')},
 'allrisnetm': {'slug': 'allrisnetm',
                'stadt': 'Amt Efeuberg-Brombeerau',
                'base': 'https://allrisnet-m.example.org/public/',
                'kommune_namen': ('Gemeinde Efeuberg',
                                  'Gemeinde Kamillenstedt',
                                  'Gemeinde Minzdorf',
                                  'Gemeinde Brombeerau',
                                  'Gemeinde Kerbelloh',
                                  'Gemeinde Hopfenwisch',
                                  'Gemeinde Salbeifeld',
                                  'Gemeinde Lavendelmoor',
                                  'Gemeinde Malvenkamp'),
                'vorlagenart_karte': {'Vorlage': 'Beschlussvorlage'}},
 'allrisnetn': {'slug': 'allrisnetn',
                'stadt': 'Amt Kalmusau',
                'base': 'https://allrisnet-n.example.org/public/',
                'kommune_namen': ('Gemeinde Salbeikoog',
                                  'Gemeinde Minzwisch',
                                  'Gemeinde Kamillenrade',
                                  'Gemeinde Wickenstedt',
                                  'Stadt Kalmus',
                                  'Gemeinde Thymianau',
                                  'Gemeinde Lavendelbek',
                                  'Gemeinde Kerbelhagen')},
 'allrisneto': {'slug': 'allrisneto',
                'stadt': 'Amt Zirbenau',
                'base': 'https://allrisnet-o.example.org/public/'}}


_FAMILIEN = {"session": SESSION, "oparl": OPARL, "allris": ALLRIS,
             "regisafe": REGISAFE, "allrisnet": ALLRISNET}


def registry(familie: str) -> dict:
    """Frische Kopie der Test-cfgs einer Familie (Tests dürfen sie verändern)."""
    return copy.deepcopy(_FAMILIEN[familie])


def alle() -> dict:
    out = {}
    for d in _FAMILIEN.values():
        out.update(copy.deepcopy(d))
    return out


def cfg(slug: str) -> dict:
    return alle()[slug]


_MODUL_FAMILIE = {"adapter_session": "session", "adapter_oparl": "oparl",
                  "adapter_allris": "allris", "adapter_regisafe": "regisafe",
                  "adapter_allrisnet": "allrisnet"}


def einsetzen(monkeypatch, *adapter):
    """Trägt die Test-cfgs ihrer Familie für die Dauer eines Tests in die
    Registry der Adapter-Module ein (neben den echten Einträgen). Am selben
    Dict-Objekt, damit auch Tabellen, die die Registry beim Import gebunden
    haben (`scrape_incremental._REGISTRIES`, `GRUPPEN`), sie sehen."""
    for modul in adapter:
        familie = _MODUL_FAMILIE[modul.__name__]
        for slug, c in registry(familie).items():
            monkeypatch.setitem(modul.CITIES, slug, c)


def oparl_ohne_cfg_wie(monkeypatch, slug: str = "oparla"):
    """Für Mapper-Tests, die eine OParl-Funktion ohne cfg aufrufen: sie laufen
    mit der cfg des Testportals (cc-eGov-Dialekt). Der Adapter selbst kennt
    keinen Default."""
    import adapter_oparl
    standard = cfg(slug)
    monkeypatch.setattr(adapter_oparl, "_pflicht", lambda c: c or standard)


def betreff_bruecke_wie(monkeypatch, *slugs):
    """Schaltet die Betreff-Brücke (top_verknuepfung.BETREFF_SLUGS) für die
    Test-Portale frei. Sie gilt für den OParl-Dialekt cc-eGov."""
    import top_verknuepfung
    monkeypatch.setattr(top_verknuepfung, "BETREFF_SLUGS", tuple(slugs) or ("oparla",))


#: Storyalarm-Abdeckung der Tests: ab Werk ist `storyalarm_katalog.ABDECKUNG`
#: leer, die Tests tragen Melle ein.
STORYALARM_ABDECKUNG = {"osnabrueck": ["melle"]}


def storyalarm_abdeckung(monkeypatch, abdeckung=None):
    import storyalarm_katalog
    monkeypatch.setattr(storyalarm_katalog, "ABDECKUNG",
                        copy.deepcopy(abdeckung or STORYALARM_ABDECKUNG))
